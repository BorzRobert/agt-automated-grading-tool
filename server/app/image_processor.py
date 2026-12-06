import os
import statistics

import cv2
import numpy as np
from typing import Iterator, List, Optional, Tuple


class GridDetectionError(RuntimeError):
    """Raised when the answer grid cannot be located on a sheet.

    Carries structured diagnostics (image name, failing stage, projection
    stats) in addition to the human-readable message, to speed up triage.
    """

    def __init__(self, message: str, **diagnostics):
        super().__init__(message)
        self.diagnostics = diagnostics


class ImageProcessor:
    """Detect guiding lines and extract answer boxes coordinates."""

    # Relative-to-max thresholds used to decide whether a projection value
    # represents a guide line. Primary value matches the original hardcoded
    # behavior; the fallback values are only used if the primary attempt
    # yields an inconsistent (odd or zero) number of lines.
    SEPARATOR_RELATIVE_THRESHOLD = 0.4
    LINE_RELATIVE_THRESHOLD = 0.5
    ADAPTIVE_THRESHOLD_FLOOR = 0.2
    ADAPTIVE_THRESHOLD_STEP = 0.05

    # Real scanned sheets often register the same physical line twice, a few
    # pixels apart (ink bleed/double strokes); 20px comfortably merges those
    # duplicates while staying well below genuine row/column pitch (~35px+).
    MINIMUM_LINE_GAP = 20
    LEFT_FRACTION = 0.15  # Use only left 15% of the image to detect horizontal lines
    SEPARATOR_CROP_MARGIN = 10

    # A line whose gap to its neighbor exceeds this multiple of the median
    # gap is considered an isolated stray mark (e.g. a signature underline)
    # rather than part of the regular grid, and is trimmed from the ends.
    OUTLIER_GAP_RATIO = 3.0

    # Runs (contiguous above-threshold spans) in the vertical projection no
    # wider than this are a single thin guide line stroke (use its midpoint);
    # wider runs are a checkbox column whose left/right edges have visually
    # merged with interior fill ink, so both edges (run start/end) are used.
    LINE_MAX_THICKNESS = 26

    # Runs separated by less than this are coalesced into one (handles a
    # double-registered stroke, or a column's fill briefly dipping below
    # threshold and splitting what should be one run into two).
    RUN_MERGE_GAP = 25

    # Real scans sometimes have a thin dark shadow line right at the
    # physical page/scanner-bed edge; excluding this margin from vertical
    # line detection keeps it from being mistaken for the grid's outer
    # frame border (which sits well inside this margin in practice).
    PAGE_EDGE_MARGIN = 15

    # Deskew is skipped for angles smaller than this (already-aligned scans
    # are processed identically to before) and for angles larger than the
    # max (likely noise rather than a real skew, correcting could hurt).
    # Real-world testing showed sub-2-degree "corrections" tend to do more
    # harm than good (rotation interpolation adds noise around densely
    # packed guide marks), so only clearly skewed scans are corrected.
    MIN_SKEW_CORRECTION_DEGREES = 2.0
    MAX_SKEW_CORRECTION_DEGREES = 15.0

    # Residual skew below MIN_SKEW_CORRECTION_DEGREES still shifts the boxes
    # (built from guide lines far away from the checkboxes) by up to about
    # half a box. Each box is therefore snapped onto the printed checkbox
    # outline found within this search margin (as a ratio of the box size).
    BOX_SNAP_MARGIN_RATIO = 0.6
    # Minimum frame-vs-surrounding contrast for a snapped position to be trusted.
    BOX_SNAP_MIN_SCORE = 0.12
    # A snapped position within this many pixels of the fitted global
    # (affine) offset model counts as an inlier of that model.
    BOX_SNAP_INLIER_PX = 3
    BOX_SNAP_MIN_INLIER_FRACTION = 0.5
    # Boxes whose median width/height ratio falls outside this range are not
    # square checkboxes, so snapping is skipped.
    BOX_SNAP_ASPECT_RANGE = (0.6, 1.6)

    # Percentile of the ink channel regarded as the blank-paper brightness.
    INK_PAPER_PERCENTILE = 70

    def __init__(self, debug):
        self.debug = debug
        self.debug_image = None

    def detect_guided_boxes(self, image_name: str, image: np.ndarray) -> Tuple[List[Tuple[int, int, int, int]], np.ndarray, int, int]:
        """Detect boxes using the guiding lines.

        Returns the boxes (row-major: all choices of question 1, then question 2, ...),
        the deskewed "ink channel" image the boxes refer to (see `_ink_channel`),
        the number of questions and the number of choices.
        """

        grayscale_image, binary_image = self._binarize(image)
        ink_image = self._ink_channel(image)

        separator_y: Optional[int] = None
        horizontal_lines: List[int] = []
        vertical_lines: List[int] = []
        boxes: List[Tuple[int, int, int, int]] = []
        crop_offset_y = 0
        skew_angle = 0.0

        try:
            grayscale_image, binary_image, skew_angle = self._deskew(grayscale_image, binary_image)
            if skew_angle != 0.0:
                ink_image = self._rotate(ink_image, skew_angle, cv2.INTER_CUBIC, cv2.BORDER_REPLICATE)

            separator_y = self._find_separator_row(binary_image)
            if separator_y is None:
                raise GridDetectionError(
                    "Could not find title separator line",
                    image_name=image_name,
                    stage="separator_detection",
                )

            crop_offset_y = separator_y + self.SEPARATOR_CROP_MARGIN
            cropped_image = binary_image[crop_offset_y:, :]

            horizontal_lines = self._find_horizontal_lines(cropped_image, crop_offset_y)
            vertical_lines = self._find_vertical_lines(cropped_image)

            number_of_questions = len(horizontal_lines) // 2
            number_of_choices = len(vertical_lines) // 2

            if number_of_questions == 0 or number_of_choices == 0:
                raise GridDetectionError(
                    "Could not detect a valid answer grid (no rows/columns found)",
                    image_name=image_name,
                    stage="line_detection",
                    horizontal_lines_found=len(horizontal_lines),
                    vertical_lines_found=len(vertical_lines),
                    skew_angle_deg=round(skew_angle, 3),
                )

            boxes = self._build_boxes(horizontal_lines, vertical_lines, number_of_questions, number_of_choices)
            boxes = self._snap_boxes_to_checkboxes(binary_image, boxes)

            return boxes, ink_image, number_of_questions, number_of_choices

        except GridDetectionError:
            raise
        except Exception as exc:
            raise GridDetectionError(
                f"Unexpected error while detecting the answer grid for '{image_name}': {exc}",
                image_name=image_name,
                stage="unknown",
            ) from exc
        finally:
            if self.debug:
                self._save_debug_visualization(
                    image_name,
                    grayscale_image,
                    horizontal_lines,
                    vertical_lines,
                    boxes,
                    crop_offset_y,
                )

    def _binarize(self, image: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
        grayscale_image = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        blur = cv2.GaussianBlur(grayscale_image, (3, 3), 0)
        _, binary_image = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
        return grayscale_image, binary_image

    def _deskew(self, grayscale_image: np.ndarray, binary_image: np.ndarray) -> Tuple[np.ndarray, np.ndarray, float]:
        """Estimate and correct small rotations before running line detection.

        No-op (returns inputs unchanged, angle=0) when the estimated skew is
        negligible or implausibly large, so already-aligned scans are
        processed identically to the original implementation.
        """
        coords = np.column_stack(np.where(binary_image > 0))
        if coords.size == 0:
            return grayscale_image, binary_image, 0.0

        angle = cv2.minAreaRect(coords)[-1]
        if angle < -45:
            angle = -(90 + angle)
        else:
            angle = -angle

        if abs(angle) < self.MIN_SKEW_CORRECTION_DEGREES or abs(angle) > self.MAX_SKEW_CORRECTION_DEGREES:
            return grayscale_image, binary_image, 0.0

        rotated_grayscale = self._rotate(grayscale_image, angle, cv2.INTER_CUBIC, cv2.BORDER_REPLICATE)
        rotated_binary = self._rotate(binary_image, angle, cv2.INTER_NEAREST, cv2.BORDER_CONSTANT)

        return rotated_grayscale, rotated_binary, angle

    @staticmethod
    def _rotate(image: np.ndarray, angle: float, interpolation: int, border_mode: int) -> np.ndarray:
        height, width = image.shape[:2]
        rotation_matrix = cv2.getRotationMatrix2D((width // 2, height // 2), angle, 1.0)
        return cv2.warpAffine(
            image, rotation_matrix, (width, height),
            flags=interpolation, borderMode=border_mode, borderValue=0,
        )

    def _ink_channel(self, image: np.ndarray) -> np.ndarray:
        """Brightness image where any ink (black, blue, ...) is dark and blank paper is ~255.

        The per-pixel minimum over the colour channels keeps pale coloured
        pen strokes clearly darker than the paper (a plain grayscale
        conversion washes them out), and the result is scaled so that the
        paper level is 255 regardless of scanner exposure/paper tint.
        """
        ink = image.min(axis=2) if image.ndim == 3 else image
        paper_level = float(np.percentile(ink, self.INK_PAPER_PERCENTILE))
        if paper_level < 1.0:
            return ink.copy()
        return np.clip(ink.astype(np.float32) * (255.0 / paper_level), 0, 255).astype(np.uint8)

    def _snap_boxes_to_checkboxes(
        self,
        binary_image: np.ndarray,
        boxes: List[Tuple[int, int, int, int]],
    ) -> List[Tuple[int, int, int, int]]:
        """Align the guide-line based boxes with the printed checkbox outlines.

        Each box is matched against a square-frame template around its
        nominal position, then a global affine offset model (robustly fitted
        to all matches) gives the final position, which removes the drift
        caused by small residual skew and outlier matches. The original boxes
        are returned unchanged when no reliable checkbox outlines are found
        (e.g. grids without printed squares).
        """
        if len(boxes) < 6:
            return boxes
        widths = np.array([b[2] for b in boxes], dtype=float)
        heights = np.array([b[3] for b in boxes], dtype=float)
        side = int(round(float(np.median(heights))))
        aspect = float(np.median(widths)) / max(float(np.median(heights)), 1.0)
        if side < 12 or not (self.BOX_SNAP_ASPECT_RANGE[0] <= aspect <= self.BOX_SNAP_ASPECT_RANGE[1]):
            return boxes

        thickness = max(2, int(round(side * 0.1)))
        margin = int(round(side * self.BOX_SNAP_MARGIN_RATIO))
        kernel_size = side + 2 * thickness
        frame_mask = np.zeros((kernel_size, kernel_size), dtype=bool)
        frame_mask[thickness:-thickness, thickness:-thickness] = True
        frame_mask[2 * thickness:-2 * thickness, 2 * thickness:-2 * thickness] = False
        outside_mask = np.ones((kernel_size, kernel_size), dtype=bool)
        outside_mask[thickness:-thickness, thickness:-thickness] = False
        kernel = np.zeros((kernel_size, kernel_size), dtype=np.float32)
        kernel[frame_mask] = 1.0 / frame_mask.sum()
        kernel[outside_mask] = -1.0 / outside_mask.sum()

        ink = (binary_image > 0).astype(np.float32)
        image_height, image_width = ink.shape
        search = kernel_size + 2 * margin
        matches: List[Optional[Tuple[int, int]]] = []
        for x, y, width, height in boxes:
            left = int(round(x + width / 2.0 - side / 2.0 - thickness - margin))
            top = int(round(y + height / 2.0 - side / 2.0 - thickness - margin))
            if left < 0 or top < 0 or left + search > image_width or top + search > image_height:
                matches.append(None)
                continue
            response = cv2.matchTemplate(ink[top:top + search, left:left + search], kernel, cv2.TM_CCORR)
            _, best_score, _, best_location = cv2.minMaxLoc(response)
            if best_score < self.BOX_SNAP_MIN_SCORE:
                matches.append(None)
                continue
            matches.append((left + best_location[0] + thickness, top + best_location[1] + thickness))

        usable = [i for i, match in enumerate(matches) if match is not None]
        if len(usable) < max(6, int(len(boxes) * self.BOX_SNAP_MIN_INLIER_FRACTION)):
            return boxes

        design = np.array([[1.0, boxes[i][0], boxes[i][1]] for i in usable])
        coefficients = []
        inliers = np.ones(len(usable), dtype=bool)
        for axis in (0, 1):
            offsets = np.array([matches[i][axis] - boxes[i][axis] for i in usable], dtype=float)
            axis_inliers = np.ones(len(usable), dtype=bool)
            coefficient = np.zeros(3)
            for _ in range(5):
                if axis_inliers.sum() < 3:
                    return boxes
                coefficient, *_ = np.linalg.lstsq(design[axis_inliers], offsets[axis_inliers], rcond=None)
                residual = np.abs(design @ coefficient - offsets)
                axis_inliers = residual <= max(2.0, 2.5 * float(np.median(residual[axis_inliers])))
            coefficients.append(coefficient)
            inliers &= residual <= self.BOX_SNAP_INLIER_PX
        if inliers.sum() < max(6, int(len(boxes) * self.BOX_SNAP_MIN_INLIER_FRACTION)):
            return boxes

        snapped = []
        for x, y, _, _ in boxes:
            new_x = x + coefficients[0][0] + coefficients[0][1] * x + coefficients[0][2] * y
            new_y = y + coefficients[1][0] + coefficients[1][1] * x + coefficients[1][2] * y
            snapped.append((max(0, int(round(new_x))), max(0, int(round(new_y))), side, side))
        return snapped

    @staticmethod
    def _adaptive_thresholds(start: float, floor: float, step: float) -> Iterator[float]:
        """Yield relative thresholds from `start` down to `floor` (inclusive)."""
        value = start
        while value >= floor - 1e-9:
            yield round(value, 4)
            value -= step

    def _find_separator_row(self, binary_image: np.ndarray) -> Optional[int]:
        """Find the horizontal line separating the title area from the grid."""
        row_sum = np.sum(binary_image, axis=1)
        max_row_sum = np.max(row_sum)
        if max_row_sum <= 0:
            return None

        for relative_threshold in self._adaptive_thresholds(
            self.SEPARATOR_RELATIVE_THRESHOLD, self.ADAPTIVE_THRESHOLD_FLOOR, self.ADAPTIVE_THRESHOLD_STEP
        ):
            threshold_value = relative_threshold * max_row_sum
            for y, val in enumerate(row_sum):
                if val > threshold_value:
                    return y
        return None

    def _peaks_from_projection(
        self,
        projection: np.ndarray,
        relative_threshold: float,
        offset: int,
        valid_range: Tuple[int, int],
    ) -> List[int]:
        max_value = np.max(projection)
        if max_value <= 0:
            return []
        threshold_value = relative_threshold * max_value
        lines: List[int] = []
        start, end = valid_range
        for i in range(start, end):
            if projection[i] > threshold_value:
                coordinate = i + offset
                if not lines or coordinate - lines[-1] > self.MINIMUM_LINE_GAP:
                    lines.append(coordinate)
        return lines

    def _find_horizontal_lines(self, cropped_image: np.ndarray, crop_offset_y: int) -> List[int]:
        """Detect the horizontal guiding lines present on the left side of the paper."""
        cropped_image_height, cropped_image_width = cropped_image.shape
        valid_width = int(cropped_image_width * self.LEFT_FRACTION)
        left_part = cropped_image[:, :valid_width]
        horizontal_sum = np.sum(left_part, axis=1)

        lines: List[int] = []
        for relative_threshold in self._adaptive_thresholds(
            self.LINE_RELATIVE_THRESHOLD, self.ADAPTIVE_THRESHOLD_FLOOR, self.ADAPTIVE_THRESHOLD_STEP
        ):
            lines = self._trim_outlier_lines(self._peaks_from_projection(
                horizontal_sum, relative_threshold, crop_offset_y, (1, cropped_image_height - 1)
            ))
            if lines and len(lines) % 2 == 0:
                return lines
        return lines

    def _find_vertical_lines(self, cropped_image: np.ndarray) -> List[int]:
        """Detect vertical guiding lines present across the area containing the answers.

        Real scans frequently have some choices filled in enough that a
        column's left/right box edges visually bridge into one contiguous
        "blob" in the projection (border + interior ink), while other,
        lightly-marked columns still show as two separate thin edges. Both
        shapes are handled uniformly via contiguous above-threshold runs:
        a thin run (~line stroke width) contributes its single midpoint,
        a wide run (~box width or more) contributes its start and end as
        the two edges. The outer left/right frame border is always the
        first/last run and is dropped. Because the "right" relative
        threshold varies per-image (too high starves faint columns, too
        low reintroduces noise), every threshold in the adaptive range is
        tried and the most common (most stable) resulting line count wins,
        preferring the highest threshold that achieves it.
        """
        _, cropped_image_width = cropped_image.shape
        vertical_sum = np.sum(cropped_image, axis=0)
        valid_range = (self.PAGE_EDGE_MARGIN, max(self.PAGE_EDGE_MARGIN + 1, cropped_image_width - self.PAGE_EDGE_MARGIN))

        candidates: dict[float, List[int]] = {}
        for relative_threshold in self._adaptive_thresholds(
            self.LINE_RELATIVE_THRESHOLD, self.ADAPTIVE_THRESHOLD_FLOOR, self.ADAPTIVE_THRESHOLD_STEP
        ):
            runs = self._merge_close_runs(
                self._contiguous_runs(vertical_sum, relative_threshold, 0, valid_range),
                self.RUN_MERGE_GAP,
            )
            if len(runs) < 3:
                continue
            lines = self._runs_to_lines(runs[1:-1])  # drop the outer frame border runs
            if lines and len(lines) % 2 == 0:
                candidates[relative_threshold] = lines

        if not candidates:
            return []

        vote_counts: dict[int, int] = {}
        for lines in candidates.values():
            vote_counts[len(lines)] = vote_counts.get(len(lines), 0) + 1
        best_length = max(vote_counts, key=lambda length: (vote_counts[length], length))

        for relative_threshold in sorted(candidates, reverse=True):
            if len(candidates[relative_threshold]) == best_length:
                return candidates[relative_threshold]
        return []

    def _contiguous_runs(
        self,
        projection: np.ndarray,
        relative_threshold: float,
        offset: int,
        valid_range: Tuple[int, int],
    ) -> List[Tuple[int, int]]:
        """Find (start, end) ranges (inclusive, in original coordinates) where the projection exceeds the threshold."""
        max_value = np.max(projection)
        if max_value <= 0:
            return []
        threshold_value = relative_threshold * max_value
        start, end = valid_range
        runs: List[Tuple[int, int]] = []
        run_start: Optional[int] = None
        for i in range(start, end):
            if projection[i] > threshold_value:
                if run_start is None:
                    run_start = i
            elif run_start is not None:
                runs.append((run_start + offset, i - 1 + offset))
                run_start = None
        if run_start is not None:
            runs.append((run_start + offset, end - 1 + offset))
        return runs

    def _merge_close_runs(self, runs: List[Tuple[int, int]], max_gap: int) -> List[Tuple[int, int]]:
        """Coalesce runs separated by a small gap (double-registered strokes, or a column's fill briefly dipping below threshold)."""
        if not runs:
            return runs
        merged = [runs[0]]
        for start, end in runs[1:]:
            last_start, last_end = merged[-1]
            if start - last_end <= max_gap:
                merged[-1] = (last_start, end)
            else:
                merged.append((start, end))
        return merged

    def _runs_to_lines(self, runs: List[Tuple[int, int]]) -> List[int]:
        """Convert runs to line coordinates: a thin run is one edge (its start), a wide run is a box (its two edges)."""
        lines: List[int] = []
        for run_start, run_end in runs:
            if run_end - run_start <= self.LINE_MAX_THICKNESS:
                lines.append(run_start)
            else:
                lines.append(run_start)
                lines.append(run_end)
        return lines

    def _trim_outlier_lines(self, lines: List[int]) -> List[int]:
        """Drop leading/trailing lines whose gap dwarfs the regular grid pitch."""
        lines = list(lines)
        while len(lines) > 2:
            gaps = [b - a for a, b in zip(lines, lines[1:])]
            median_gap = statistics.median(gaps)
            if median_gap <= 0:
                break
            if gaps[0] > self.OUTLIER_GAP_RATIO * median_gap:
                lines.pop(0)
            elif gaps[-1] > self.OUTLIER_GAP_RATIO * median_gap:
                lines.pop()
            else:
                break
        return lines

    def _build_boxes(
        self,
        horizontal_lines: List[int],
        vertical_lines: List[int],
        number_of_questions: int,
        number_of_choices: int,
    ) -> List[Tuple[int, int, int, int]]:
        boxes = []
        for i in range(0, 2 * number_of_questions, 2):
            y1, y2 = horizontal_lines[i], horizontal_lines[i + 1]
            for j in range(0, 2 * number_of_choices, 2):
                x1, x2 = vertical_lines[j], vertical_lines[j + 1]
                boxes.append((x1, y1, x2 - x1, y2 - y1))
        return boxes

    def _save_debug_visualization(
        self,
        image_name: str,
        grayscale_image: Optional[np.ndarray],
        horizontal_lines: List[int],
        vertical_lines: List[int],
        boxes: List[Tuple[int, int, int, int]],
        crop_offset_y: int,
    ):
        """Build and persist the debug visualization, even for partial/failed detections."""
        if grayscale_image is None:
            return

        height, width = grayscale_image.shape
        debug_visualization_image = cv2.cvtColor(grayscale_image, cv2.COLOR_GRAY2BGR)

        # Draw each horizontal line on debug_visualization_image in red
        for y in horizontal_lines:
            cv2.line(debug_visualization_image, (0, y), (width, y), (0, 0, 255), 2)

        # Draw each vertical line on debug_visualization_image in blue
        for x in vertical_lines:
            cv2.line(debug_visualization_image, (x, crop_offset_y), (x, height), (255, 0, 0), 2)

        # Draw each box on debug_visualization_image in green
        for (x, y, box_width, box_height) in boxes:
            top_left = (x, y)
            bottom_right = (x + box_width, y + box_height)
            cv2.rectangle(debug_visualization_image, top_left, bottom_right, (0, 255, 0), 3)

        self.debug_image = debug_visualization_image
        self.save_debug_image(f"debug_results/{image_name}")

    def save_debug_image(self, output_path: str):
        """Save the image showing detected lines and boxes (if debug=True)."""
        if hasattr(self, "debug_image") and self.debug_image is not None:
            output_dir = os.path.dirname(output_path)
            if output_dir:
                os.makedirs(output_dir, exist_ok=True)
            cv2.imwrite(output_path, self.debug_image)
            print(f"[DEBUG] Saved debug visualization to: {output_path}")
        else:
            print("[DEBUG] No debug image available. Make sure debug=True when detecting.")
