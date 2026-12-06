import zipfile
from io import BytesIO

import numpy as np
import pytest
from fastapi.testclient import TestClient

from image_processor import ImageProcessor
from main import app
from template_generator import (
    HEADER_RIGHT_MARGIN_IN,
    HEADER_LEFT_MARGIN_IN,
    MAX_CHOICES,
    MAX_QUESTIONS,
    MIN_CHOICES,
    MIN_QUESTIONS,
    build_template_zip_bytes,
    generate_blank_config,
    generate_template_image,
    generate_template_pdf_bytes,
    sanitize_exam_title,
    unsupported_title_characters,
    _px,
    PAGE_WIDTH_IN,
    PAGE_HEIGHT_IN,
)


class TestGenerateTemplateImage:
    @pytest.mark.parametrize("question_count", [MIN_QUESTIONS, 10, 20, MAX_QUESTIONS])
    def test_image_dimensions_match_expected_page_size(self, question_count):
        image = generate_template_image(question_count)
        assert image.shape == (_px(PAGE_HEIGHT_IN), _px(PAGE_WIDTH_IN), 3)

    @pytest.mark.parametrize(
        "question_count,number_of_choices",
        [
            (MIN_QUESTIONS, MIN_CHOICES),
            (MIN_QUESTIONS, 4),
            (MIN_QUESTIONS, MAX_CHOICES),
            (10, 4),
            (20, 6),
            (MAX_QUESTIONS, 4),
            (MAX_QUESTIONS, MAX_CHOICES),
        ],
    )
    def test_generated_template_is_detector_compatible(self, question_count, number_of_choices):
        """A freshly generated (unfilled) template must round-trip through
        the real detector with the exact question/choice counts it was
        generated for - this is what guarantees a filled-in scan of a
        printed template will actually be gradable."""
        image = generate_template_image(question_count, number_of_choices)
        processor = ImageProcessor(debug=False)

        boxes, _, detected_questions, detected_choices = processor.detect_guided_boxes(
            f"template_{question_count}_{number_of_choices}.png", image
        )

        assert detected_questions == question_count
        assert detected_choices == number_of_choices
        assert len(boxes) == question_count * number_of_choices

    @pytest.mark.parametrize("invalid_question_count", [MIN_QUESTIONS - 1, MAX_QUESTIONS + 1])
    def test_out_of_range_question_count_rejected(self, invalid_question_count):
        with pytest.raises(ValueError):
            generate_template_image(invalid_question_count)

    @pytest.mark.parametrize("invalid_choice_count", [MIN_CHOICES - 1, MAX_CHOICES + 1])
    def test_out_of_range_choice_count_rejected(self, invalid_choice_count):
        with pytest.raises(ValueError):
            generate_template_image(10, invalid_choice_count)


class TestGenerateTemplatePdfAndConfig:
    def test_pdf_bytes_start_with_pdf_header(self):
        pdf_bytes = generate_template_pdf_bytes(10)
        assert pdf_bytes.startswith(b"%PDF-")

    def test_blank_config_has_placeholder_for_every_question(self):
        config = generate_blank_config(5)
        assert config == {"correct_answers": {"1": "A", "2": "A", "3": "A", "4": "A", "5": "A"}}

    def test_zip_contains_pdf_and_config(self):
        zip_bytes = build_template_zip_bytes(10, 4)
        zf = zipfile.ZipFile(BytesIO(zip_bytes))

        assert set(zf.namelist()) == {"template_10.pdf", "config.json"}
        assert zf.read("template_10.pdf").startswith(b"%PDF-")


class TestExamTitle:
    @pytest.mark.parametrize(
        "title",
        ["Biology", "Matematică – Clasa a X-a (Șțăîâ)", "A" * 60, "试题 Test"],
    )
    def test_titled_template_is_detector_compatible(self, title):
        image = generate_template_image(20, 4, title)
        boxes, _, questions, choices = ImageProcessor(debug=False).detect_guided_boxes("titled.png", image)

        assert (questions, choices, len(boxes)) == (20, 4, 80)

    def test_title_is_drawn_inside_the_header_band(self):
        blank = generate_template_image(10, 4, "x")
        titled = generate_template_image(10, 4, "Matematică " * 5)
        changed = np.argwhere(np.any(blank != titled, axis=2))

        left = _px(HEADER_LEFT_MARGIN_IN)
        right = _px(PAGE_WIDTH_IN) - _px(HEADER_RIGHT_MARGIN_IN)
        assert changed[:, 1].min() >= left
        assert changed[:, 1].max() <= right
        assert changed[:, 0].max() < _px(0.4 + 0.6 + 0.15)

    def test_diacritics_do_not_render_as_replacement_glyph(self):
        assert unsupported_title_characters("Șțăîâ Ș") == []
        assert unsupported_title_characters("a\u0378") == ["\u0378"]

    def test_sanitize_normalises_and_strips_hostile_characters(self):
        raw = "  Exa\u202em\u200b\u0000 \n\t Title\u2066 e\u0301 "
        assert sanitize_exam_title(raw) == "Exam Title \u00e9"

    @pytest.mark.parametrize("title", ["", "   ", "\u200b\u202e\x00", "A" * 61])
    def test_unusable_titles_rejected(self, title):
        with pytest.raises(ValueError):
            sanitize_exam_title(title)

    def test_sixty_characters_accepted(self):
        assert sanitize_exam_title("A" * 60) == "A" * 60


class TestTemplateEndpoint:
    def setup_method(self):
        self.client = TestClient(app)

    def test_title_is_accepted_and_unsupported_characters_reported(self):
        ok = self.client.get("/templates/10", params={"exam_title": "Matematică Ș"})
        assert ok.status_code == 200
        assert "x-title-unsupported-characters" not in ok.headers

        odd = self.client.get("/templates/10", params={"exam_title": "Test \u0378"})
        assert odd.status_code == 200
        assert odd.headers["x-title-unsupported-characters"] == "378"

    @pytest.mark.parametrize("title", ["", "   ", "A" * 61])
    def test_invalid_title_returns_400(self, title):
        response = self.client.get("/templates/10", params={"exam_title": title})
        assert response.status_code == 400

    @pytest.mark.parametrize("question_count", [MIN_QUESTIONS, MAX_QUESTIONS])
    def test_in_range_question_count_returns_valid_zip(self, question_count):
        response = self.client.get(f"/templates/{question_count}")

        assert response.status_code == 200
        assert response.headers["content-type"] == "application/zip"

        zf = zipfile.ZipFile(BytesIO(response.content))
        assert set(zf.namelist()) == {f"template_{question_count}.pdf", "config.json"}

    @pytest.mark.parametrize("invalid_question_count", [MIN_QUESTIONS - 1, MAX_QUESTIONS + 1])
    def test_out_of_range_question_count_returns_400(self, invalid_question_count):
        response = self.client.get(f"/templates/{invalid_question_count}")
        assert response.status_code == 400

    @pytest.mark.parametrize("invalid_choice_count", [MIN_CHOICES - 1, MAX_CHOICES + 1])
    def test_out_of_range_choice_count_returns_400(self, invalid_choice_count):
        response = self.client.get("/templates/10", params={"number_of_choices": invalid_choice_count})
        assert response.status_code == 400
