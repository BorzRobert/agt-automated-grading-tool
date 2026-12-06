import cv2
import numpy as np


def load_image_from_bytes(data: bytes) -> np.ndarray:
    image_array = np.frombuffer(data, np.uint8)
    image_array_decoded = cv2.imdecode(image_array, cv2.IMREAD_COLOR)
    if image_array_decoded is None:
        raise ValueError("Could not decode image")
    return image_array_decoded

# Pixels below this level of the paper-normalised ink channel count as ink.
INK_LEVEL = 217  # 85 % of the paper brightness (255)


def compute_fill_confidence(region_of_interest_gray: np.ndarray) -> float:
    """Fraction (0..1) of the region covered by ink.

    Expects the interior of a checkbox taken from the paper-normalised ink
    channel produced by `ImageProcessor` (paper ~255, any pen colour dark).
    An empty box is ~0 and a filled box is typically above 0.5, even when
    marked with a pale or hatched pen stroke.
    """
    total = region_of_interest_gray.size
    if total == 0:
        return 0.0
    return float(np.count_nonzero(region_of_interest_gray < INK_LEVEL) / total)
