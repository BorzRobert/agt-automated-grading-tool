from typing import List, Dict

from app.utils import load_image_from_bytes, compute_fill_confidence
from app.image_processor import ImageProcessor
from app.models import BoxResult, GradeResult

LETTER_MAP = ["A", "B", "C", "D", "E", "F"]

class Grader:
    def __init__(self, debug):
        self.image_processor = ImageProcessor(debug=debug)
        self.debug = debug

    def grade(
        self,
        image_name: str,
        image_bytes: bytes,
        configuration: dict,
        fill_threshold: float = 0.5,
    ) -> GradeResult:
        image = load_image_from_bytes(image_bytes)
        boxes, ink_image, number_of__questions, number_of_choices = self.image_processor.detect_guided_boxes(image_name, image)

        # The detector returns boxes row-major (all choices of question 1, then question 2, ...).
        # Chunking is used instead of grouping by y because residual skew makes boxes of one row differ in y.
        question_boxes = [
            boxes[start:start + number_of_choices]
            for start in range(0, len(boxes), number_of_choices)
        ][:number_of__questions]

        per_question_results = []
        correct_count = 0
        for question_index, row in enumerate(question_boxes, start=1):
            letter_confidence: Dict[str, float] = {}
            selected_letters: List[str] = []

            for current_index, box in enumerate(row):
                if current_index >= number_of_choices:
                    break
                letter = LETTER_MAP[current_index] if current_index < len(LETTER_MAP) else f"Col{current_index+1}"
                x, y, w, h = box
                # Only the interior is measured so the printed box outline never counts as ink.
                inset = int(min(w, h) * 0.25)
                region_of_interest = ink_image[y + inset:y + h - inset, x + inset:x + w - inset]
                confidence = compute_fill_confidence(region_of_interest)
                letter_confidence[letter] = confidence
                if confidence > fill_threshold:
                    selected_letters.append(letter)

            correct_answer = configuration.get(question_index)
            if correct_answer is None:
                is_correct = None
            else:
                correct_set = {correct_answer} if isinstance(correct_answer, str) else set(correct_answer)
                selected_set = set(selected_letters)
                is_correct = selected_set == correct_set
                if is_correct:
                    correct_count += 1

            per_question_results.append(BoxResult(
                question=question_index,
                selected=selected_letters,
                is_correct=is_correct,
                confidences=letter_confidence
            ))

        score_percent = (correct_count / number_of__questions) * 100.0 if number_of__questions else 0.0

        return GradeResult(
            total_questions=number_of__questions,
            correct_count=correct_count,
            score_percent=round(score_percent, 4),
            per_question=per_question_results,
            debug={
                "boxes_detected": len(boxes),
                "rows": len(question_boxes),
                "questions_detected": number_of__questions,
                "choices_detected": number_of_choices
            } if self.debug else None
        )
