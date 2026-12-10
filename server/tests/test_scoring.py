import asyncio
from io import BytesIO

import numpy as np
import pytest
from fastapi import HTTPException, UploadFile

from app import grader as grader_module
from app.config_loader import load_config_from_json_bytes
from app.grader import Grader
from app.main import grade_endpoint
from app.models import ScoringPolicy
from app.scoring import resolve_scoring, score_question

PARTIAL = ScoringPolicy(mode="partial")


def test_full_credit_for_exact_match_in_partial_mode():
    assert score_question(["A", "C"], ["A", "C"], PARTIAL, 1) == (1.0, 1.0, True)


def test_partial_credit_for_some_correct_answers():
    awarded, max_points, full = score_question(["A", "B"], ["A", "B", "C"], PARTIAL, 1)
    assert (awarded, max_points, full) == (0.67, 1.0, False)


def test_no_selection_scores_zero():
    assert score_question([], ["A", "C"], PARTIAL, 1) == (0.0, 1.0, False)


@pytest.mark.parametrize(
    "penalty, expected",
    [(1.0, 0.0), (0.5, 0.25), (0.0, 0.5)],
)
def test_wrong_extra_selection_is_penalised(penalty, expected):
    policy = ScoringPolicy(mode="partial", wrong_penalty=penalty)
    awarded, _, full = score_question(["A", "D"], ["A", "B"], policy, 1)
    assert awarded == expected
    assert full is False


def test_fraction_never_goes_below_zero_or_above_one():
    assert score_question(["C", "D"], ["A", "B"], PARTIAL, 1)[0] == 0.0
    assert score_question(["A", "B", "C"], ["A", "B"], ScoringPolicy(mode="partial", wrong_penalty=0), 1)[0] == 1.0


def test_single_answer_questions_stay_binary():
    policy = ScoringPolicy(mode="partial", wrong_penalty=0.0)
    assert score_question(["A", "B"], ["A"], policy, 1) == (0.0, 1.0, False)
    assert score_question(["A"], ["A"], policy, 1) == (1.0, 1.0, True)


def test_all_or_nothing_never_gives_partial_credit():
    assert score_question(["A"], ["A", "B"], ScoringPolicy(), 1) == (0.0, 1.0, False)


def test_points_per_question_and_overrides():
    policy = ScoringPolicy(mode="partial", points_per_question=2, points={3: 5})
    assert score_question(["A"], ["A", "B"], policy, 1) == (1.0, 2.0, False)
    assert score_question(["A", "B"], ["A", "B"], policy, 3) == (5.0, 5.0, True)


def test_ui_values_win_over_the_config_policy():
    config = ScoringPolicy(mode="partial", wrong_penalty=0.5, points={2: 3})
    merged = resolve_scoring(config, wrong_penalty=0.0, points_per_question=2)
    assert merged.mode == "partial"
    assert merged.wrong_penalty == 0.0
    assert merged.points_per_question == 2
    assert merged.points == {2: 3}


def test_missing_policy_means_all_or_nothing():
    assert resolve_scoring(None) == ScoringPolicy()


@pytest.mark.parametrize("kwargs", [{"mode": "bogus"}, {"wrong_penalty": 1.5}, {"points_per_question": 0}])
def test_invalid_form_values_are_rejected(kwargs):
    with pytest.raises(ValueError, match="scoring options are invalid"):
        resolve_scoring(None, **kwargs)


def test_config_scoring_is_optional_and_validated():
    plain = load_config_from_json_bytes(b'{"correct_answers": {"1": "A"}}')
    assert plain.scoring is None

    config = load_config_from_json_bytes(
        b'{"correct_answers": {"1": ["A", "B"]}, "scoring": {"mode": "partial", "points": {"1": 2}}}'
    )
    assert config.scoring.mode == "partial"
    assert config.scoring.points == {1: 2.0}

    for bad in (
        b'{"correct_answers": {}, "scoring": {"wrong_penalty": 2}}',
        b'{"correct_answers": {}, "scoring": {"points": {"1": -1}}}',
        b'{"correct_answers": {}, "scoring": {"mode": "partial", "typo": 1}}',
    ):
        with pytest.raises(ValueError, match="scoring"):
            load_config_from_json_bytes(bad)


def test_endpoint_rejects_invalid_scoring_with_400():
    config = UploadFile(filename="config.json", file=BytesIO(b'{"correct_answers": {"1": "A"}}'))
    image = UploadFile(filename="sheet.png", file=BytesIO(b"x"))

    with pytest.raises(HTTPException) as exc_info:
        asyncio.run(grade_endpoint([image], config, 0.5, scoring_mode="bogus"))

    assert exc_info.value.status_code == 400
    assert "scoring options are invalid" in exc_info.value.detail


def _grade_with_selection(monkeypatch, selection, answers, scoring):
    """Grades a synthetic 3-question, 3-choice sheet whose `selection` rows are filled."""
    boxes = [(col * 10, row * 10, 10, 10) for row in range(3) for col in range(3)]
    image = np.zeros((30, 30), dtype=np.uint8)
    fills = iter(
        1.0 if "ABC"[index % 3] in selection.get(index // 3 + 1, "") else 0.0 for index in range(9)
    )
    monkeypatch.setattr(grader_module, "load_image_from_bytes", lambda _: image)
    monkeypatch.setattr(grader_module, "compute_fill_confidence", lambda _: next(fills))
    sheet_grader = Grader(debug=False)
    sheet_grader.image_processor = type(
        "Processor", (), {"detect_guided_boxes": lambda self, name, img: (boxes, img, 3, 3)}
    )()
    return sheet_grader.grade("sheet.png", b"x", answers, scoring=scoring)


def test_grader_derives_score_from_points(monkeypatch):
    # Q1 full, Q2 partial (1 of 2), Q3 has no key.
    result = _grade_with_selection(
        monkeypatch, {1: "AB", 2: "A", 3: "C"}, {1: ["A", "B"], 2: ["A", "B"]}, PARTIAL
    )

    assert [q.is_correct for q in result.per_question] == [True, False, None]
    assert [q.awarded_points for q in result.per_question] == [1.0, 0.5, 0.0]
    assert result.correct_count == 1
    assert result.awarded_points == 1.5
    assert result.max_points == 3.0
    assert result.score_percent == 50.0


def test_grader_without_policy_is_all_or_nothing(monkeypatch):
    result = _grade_with_selection(monkeypatch, {1: "AB", 2: "A", 3: "C"}, {1: ["A", "B"], 2: ["A", "B"]}, None)

    assert [q.awarded_points for q in result.per_question] == [1.0, 0.0, 0.0]
    assert result.score_percent == pytest.approx(33.3333)
