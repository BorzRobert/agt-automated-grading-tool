"""Generate blank answer-sheet templates compatible with `ImageProcessor`.

Mirrors the visual/geometric conventions of the checked-in reference
templates (`templates/20`, `templates/30`): a title area followed by a
full-width separator line, vertical "tick" marks bracketing each answer
column (reinforcing vertical-line detection on an otherwise blank sheet),
an outer grid frame with column letter headers, and per-question rows
made up of a left-margin horizontal tick "comb" plus one checkbox per
choice.

Every dimension is defined in inches and rendered at a fixed print DPI so
box/gap sizes stay comfortably above `ImageProcessor`'s detection
thresholds (`MINIMUM_LINE_GAP`, `LINE_MAX_THICKNESS`) regardless of
`question_count`. Nothing is written to disk - callers get raster bytes,
PDF bytes, or a ready-to-download ZIP, all built in-memory.
"""
import json
import re
import unicodedata
import zipfile
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from typing import Dict, List

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

DEFAULT_EXAM_TITLE = "Exam Title"
MAX_TITLE_LENGTH = 60

# DejaVu Sans (free licence, see LICENSE-DejaVu.txt) covers Latin, Greek and
# Cyrillic incl. Romanian diacritics; `cv2.putText` can only draw ASCII.
TITLE_FONT_PATH = Path(__file__).parent / "assets" / "fonts" / "DejaVuSans.ttf"
TITLE_FONT_MAX_PX = 56
TITLE_FONT_MIN_PX = 28
TITLE_ELLIPSIS = "\u2026"

MIN_QUESTIONS = 5
MAX_QUESTIONS = 30
MIN_CHOICES = 2
MAX_CHOICES = 6

LETTER_MAP = ["A", "B", "C", "D", "E", "F"]

DPI = 300
PAGE_WIDTH_IN = 8.5
PAGE_HEIGHT_IN = 11.0

# -- Geometry (inches). Chosen so that, at DPI above, the row gap and
# checkbox side both stay well clear of ImageProcessor.MINIMUM_LINE_GAP
# (20px) / LINE_MAX_THICKNESS (26px), and the full 30-question grid still
# fits within the Letter page height.
MARGIN_TOP_IN = 0.4
HEADER_TEXT_HEIGHT_IN = 0.6
HEADER_LEFT_MARGIN_IN = 4.75
HEADER_RIGHT_MARGIN_IN = 0.4
GAP_BEFORE_SEPARATOR_IN = 0.15
SEPARATOR_THICKNESS_IN = 0.02
GAP_AFTER_SEPARATOR_IN = 0.15
TICK_HEIGHT_IN = 0.35
GAP_BEFORE_FRAME_IN = 0.08
HEADER_LETTERS_ZONE_IN = 0.35
ROW_START_PAD_IN = 0.05
ROW_PITCH_IN = 0.28
BOX_SIDE_IN = 0.18
FRAME_BOTTOM_PAD_IN = 0.1

FRAME_LEFT_X_IN = 1.7
NUMBERING_ZONE_WIDTH_IN = 0.5
COL_START_PAD_IN = 0.05
COL_PITCH_IN = 0.75
FRAME_RIGHT_PAD_IN = 0.15

# Small filled squares at the four page corners. Their only purpose is to
# pin the convex hull used by ImageProcessor._deskew's cv2.minAreaRect to
# the page's true (axis-aligned) bounding box: without them, a sparse
# grid of strokes can have a minimum-area rotated bounding rect that's
# slightly off-axis (a geometric artifact, not a real skew), causing a
# spurious "corrective" rotation on an already-straight generated sheet.
# Kept within ImageProcessor.PAGE_EDGE_MARGIN of each edge so they're
# excluded from vertical-line candidate search; any stray contribution to
# horizontal-line detection is cleaned up by ImageProcessor's own
# outlier-line trimming (they sit far past the last real grid row).
CORNER_MARK_MARGIN_IN = 0.02
CORNER_MARK_SIZE_IN = 0.03


def _px(inches: float) -> int:
    return int(round(inches * DPI))


def _validate(question_count: int, number_of_choices: int) -> None:
    if not (MIN_QUESTIONS <= question_count <= MAX_QUESTIONS):
        raise ValueError(
            f"question_count must be between {MIN_QUESTIONS} and {MAX_QUESTIONS} (got {question_count})."
        )
    if not (MIN_CHOICES <= number_of_choices <= MAX_CHOICES):
        raise ValueError(
            f"number_of_choices must be between {MIN_CHOICES} and {MAX_CHOICES} (got {number_of_choices})."
        )


def sanitize_exam_title(title: str) -> str:
    """Normalise untrusted title text; raises `ValueError` if unusable.

    NFC-normalises, turns whitespace into single spaces and drops control,
    bidi/zero-width/format characters and unpaired surrogates.
    """
    text = unicodedata.normalize("NFC", title)
    text = "".join(" " if ch.isspace() else ch for ch in text)
    text = "".join(ch for ch in text if unicodedata.category(ch) not in ("Cc", "Cf", "Cs"))
    text = re.sub(r" {2,}", " ", text).strip()

    if not text:
        raise ValueError("The test/subject name is empty after removing unsupported characters.")
    if len(text) > MAX_TITLE_LENGTH:
        raise ValueError(f"The test/subject name must be at most {MAX_TITLE_LENGTH} characters long.")
    return text


@lru_cache(maxsize=None)
def _title_font(size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(TITLE_FONT_PATH), size)


def _missing_glyph_bytes() -> bytes:
    # U+0378 is permanently unassigned, so it always renders the font's .notdef glyph.
    return bytes(_title_font(TITLE_FONT_MAX_PX).getmask("\u0378"))


def unsupported_title_characters(title: str) -> List[str]:
    """Characters of `title` the bundled font renders as a replacement glyph (deduplicated)."""
    font = _title_font(TITLE_FONT_MAX_PX)
    notdef = _missing_glyph_bytes()
    missing: List[str] = []
    for ch in title:
        if ch.isspace() or ch in missing:
            continue
        if bytes(font.getmask(ch)) == notdef:
            missing.append(ch)
    return missing


def _fit_title(title: str, max_width: int) -> ImageFont.FreeTypeFont:
    """Largest font (down to the minimum size) in which `title` fits `max_width`."""
    for size in range(TITLE_FONT_MAX_PX, TITLE_FONT_MIN_PX - 1, -2):
        font = _title_font(size)
        if font.getlength(title) <= max_width:
            return font
    return _title_font(TITLE_FONT_MIN_PX)


def _ellipsize(title: str, font: ImageFont.FreeTypeFont, max_width: int) -> str:
    if font.getlength(title) <= max_width:
        return title
    while title and font.getlength(title + TITLE_ELLIPSIS) > max_width:
        title = title[:-1]
    return title.rstrip() + TITLE_ELLIPSIS


def _draw_title(image: np.ndarray, title: str, x: int, baseline_y: int, max_width: int) -> None:
    font = _fit_title(title, max_width)
    text = _ellipsize(title, font, max_width)

    band_top = max(0, baseline_y - font.size * 2)
    band = Image.fromarray(image[band_top:baseline_y + font.size, x:x + max_width])
    ImageDraw.Draw(band).text((0, baseline_y - band_top), text, font=font, fill=(0, 0, 0), anchor="ls")
    image[band_top:baseline_y + font.size, x:x + max_width] = np.asarray(band)


def generate_template_image(
    question_count: int,
    number_of_choices: int = 4,
    exam_title: str = DEFAULT_EXAM_TITLE,
) -> np.ndarray:
    """Render a blank answer sheet as a BGR raster image."""
    _validate(question_count, number_of_choices)
    exam_title = sanitize_exam_title(exam_title)

    font = cv2.FONT_HERSHEY_SIMPLEX
    page_width = _px(PAGE_WIDTH_IN)
    page_height = _px(PAGE_HEIGHT_IN)
    image = np.full((page_height, page_width, 3), 255, dtype=np.uint8)

    # Corner registration marks (see constant docstring above).
    mark_margin = _px(CORNER_MARK_MARGIN_IN)
    mark_size = _px(CORNER_MARK_SIZE_IN)
    for corner_x in (mark_margin, page_width - mark_margin - mark_size):
        for corner_y in (mark_margin, page_height - mark_margin - mark_size):
            cv2.rectangle(
                image, (corner_x, corner_y), (corner_x + mark_size, corner_y + mark_size), (0, 0, 0), -1
            )

    # Header labels sit to the right of the page center.
    header_left_x = _px(HEADER_LEFT_MARGIN_IN)
    header_max_width = page_width - header_left_x - _px(HEADER_RIGHT_MARGIN_IN)
    line_height = _px(HEADER_TEXT_HEIGHT_IN) // 2
    name_y = _px(MARGIN_TOP_IN) + line_height
    title_y = _px(MARGIN_TOP_IN) + 2 * line_height
    cv2.putText(image, "Name:", (header_left_x, name_y), font, 0.8, (0, 0, 0), 2, cv2.LINE_AA)
    _draw_title(image, exam_title, header_left_x, title_y, header_max_width)

    # Full-width title/answers separator line.
    separator_y = _px(MARGIN_TOP_IN + HEADER_TEXT_HEIGHT_IN + GAP_BEFORE_SEPARATOR_IN)
    separator_thickness = max(2, _px(SEPARATOR_THICKNESS_IN))
    cv2.rectangle(image, (0, separator_y), (page_width, separator_y + separator_thickness), (0, 0, 0), -1)

    # Column boundary tick marks: reinforce vertical-line detection signal
    # for an otherwise-blank sheet (no fill ink to bridge box edges yet).
    tick_top_y = separator_y + separator_thickness
    frame_top_y = tick_top_y + _px(TICK_HEIGHT_IN)
    tick_bottom_y = frame_top_y
    frame_left_x = _px(FRAME_LEFT_X_IN)
    col_start_x = _px(FRAME_LEFT_X_IN + NUMBERING_ZONE_WIDTH_IN + COL_START_PAD_IN)
    col_pitch = _px(COL_PITCH_IN)
    box_side = _px(BOX_SIDE_IN)

    for j in range(number_of_choices):
        x_left = col_start_x + j * col_pitch
        x_right = x_left + box_side
        cv2.line(image, (x_left, tick_top_y), (x_left, tick_bottom_y), (0, 0, 0), 2)
        cv2.line(image, (x_right, tick_top_y), (x_right, tick_bottom_y), (0, 0, 0), 2)

    frame_right_x = col_start_x + (number_of_choices - 1) * col_pitch + box_side + _px(FRAME_RIGHT_PAD_IN)

    # Column letter headers (A, B, C, ...), centered above each column.
    header_letters_baseline_y = frame_top_y + int(_px(HEADER_LETTERS_ZONE_IN) * 0.75)
    for j in range(number_of_choices):
        letter = LETTER_MAP[j]
        (text_width, _), _ = cv2.getTextSize(letter, font, 0.9, 2)
        x_center = col_start_x + j * col_pitch + box_side // 2
        cv2.putText(
            image, letter, (x_center - text_width // 2, header_letters_baseline_y),
            font, 0.9, (0, 0, 0), 2, cv2.LINE_AA,
        )

    # Per-question rows: left-margin comb ticks, row number, and checkboxes.
    row_start_y = frame_top_y + _px(HEADER_LETTERS_ZONE_IN + ROW_START_PAD_IN)
    row_pitch = _px(ROW_PITCH_IN)
    comb_line_length = frame_left_x

    for i in range(question_count):
        row_top = row_start_y + i * row_pitch
        row_bottom = row_top + box_side

        cv2.line(image, (0, row_top), (comb_line_length, row_top), (0, 0, 0), 2)
        cv2.line(image, (0, row_bottom), (comb_line_length, row_bottom), (0, 0, 0), 2)

        label = f"{i + 1}."
        (_, label_height), _ = cv2.getTextSize(label, font, 0.7, 2)
        label_x = frame_left_x + _px(0.1)
        label_y = row_top + (box_side + label_height) // 2
        cv2.putText(image, label, (label_x, label_y), font, 0.7, (0, 0, 0), 2, cv2.LINE_AA)

        for j in range(number_of_choices):
            x_left = col_start_x + j * col_pitch
            cv2.rectangle(image, (x_left, row_top), (x_left + box_side, row_bottom), (0, 0, 0), 2)

    frame_bottom_y = row_start_y + (question_count - 1) * row_pitch + box_side + _px(FRAME_BOTTOM_PAD_IN)

    # Outer grid frame.
    cv2.rectangle(image, (frame_left_x, frame_top_y), (frame_right_x, frame_bottom_y), (0, 0, 0), 4)

    return image


def generate_template_pdf_bytes(
    question_count: int,
    number_of_choices: int = 4,
    exam_title: str = DEFAULT_EXAM_TITLE,
) -> bytes:
    """Render the template and encode it as a print-ready, A4/Letter-scaled PDF."""
    image = generate_template_image(question_count, number_of_choices, exam_title)
    rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
    pil_image = Image.fromarray(rgb_image)

    buffer = BytesIO()
    pil_image.save(buffer, format="PDF", resolution=DPI)
    return buffer.getvalue()


def generate_blank_config(question_count: int) -> Dict:
    """Blank config skeleton (question numbers 1..N), valid against `GradeRequestConfig` as-is."""
    return {"correct_answers": {str(i): "A" for i in range(1, question_count + 1)}}


def build_template_zip_bytes(
    question_count: int,
    number_of_choices: int = 4,
    exam_title: str = DEFAULT_EXAM_TITLE,
) -> bytes:
    """Build an in-memory ZIP containing the generated PDF plus a blank config skeleton."""
    pdf_bytes = generate_template_pdf_bytes(question_count, number_of_choices, exam_title)
    config_json = json.dumps(generate_blank_config(question_count), indent=2)

    zip_buffer = BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zipf:
        zipf.writestr(f"template_{question_count}.pdf", pdf_bytes)
        zipf.writestr("config.json", config_json)

    return zip_buffer.getvalue()
