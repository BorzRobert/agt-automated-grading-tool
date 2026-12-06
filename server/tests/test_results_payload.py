import json
import zipfile
from io import BytesIO

from app import service
from app.models import BoxResult, GradeResult


def _graded_result() -> GradeResult:
    return GradeResult(
        total_questions=3,
        correct_count=1,
        score_percent=33.3333,
        per_question=[
            BoxResult(question=1, selected=["B"], is_correct=True, confidences={"A": 0.02, "B": 0.91}),
            BoxResult(question=2, selected=[], is_correct=False, confidences={"A": 0.01, "B": 0.03}),
            BoxResult(question=3, selected=["A"], is_correct=None, confidences={"A": 0.8, "B": 0.0}),
        ],
    )


def test_results_json_is_added_next_to_the_existing_files(tmp_path):
    (tmp_path / "ana.jpg").write_bytes(b"debug")
    answers = {1: "B", 2: ["C", "A"]}
    payload = service.build_results_payload(
        [("ana.jpg", _graded_result()), ("bob.jpg", _graded_result())],
        [{"filename": "bad.jpg", "reason": "no grid"}],
        answers,
        0.4,
        str(tmp_path),
    )
    rows = [{"Candidate": "ana.jpg", "Grade": 33.3, "Extended result": "{}"}]

    with zipfile.ZipFile(BytesIO(service.build_zip_bytes(rows, str(tmp_path), payload))) as archive:
        names = archive.namelist()
        parsed = json.loads(archive.read("results.json"))

    assert {"Grades.xlsx", "results.json", "debug_results/ana.jpg"} <= set(names)
    assert parsed["schema_version"] == service.RESULTS_SCHEMA_VERSION
    assert parsed["fill_threshold"] == 0.4
    assert parsed["answer_key"] == {"1": ["B"], "2": ["A", "C"]}
    assert parsed["failed_images"] == [{"filename": "bad.jpg", "reason": "no grid"}]

    ana, bob = parsed["candidates"]
    assert ana["debug_image"] == "debug_results/ana.jpg"
    assert bob["debug_image"] is None
    assert ana["grade"] == 33.3333
    questions = ana["per_question"]
    assert questions[0]["correct_answers"] == ["B"]
    assert questions[0]["confidences"]["B"] == 0.91
    assert questions[1]["correct_answers"] == ["A", "C"]
    assert questions[1]["selected"] == []
    assert questions[2]["correct_answers"] is None


def test_zip_without_payload_keeps_the_previous_layout(tmp_path):
    rows = [{"Candidate": "ana.jpg", "Grade": 50.0, "Extended result": "{}"}]
    with zipfile.ZipFile(BytesIO(service.build_zip_bytes(rows, str(tmp_path)))) as archive:
        assert archive.namelist() == ["Grades.xlsx"]
