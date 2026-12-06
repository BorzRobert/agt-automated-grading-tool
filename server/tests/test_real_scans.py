"""Regression suite on real (anonymised) scanned answer sheets with ground truth.

`fixtures/real_scans/manifest.json` stores, per image, the answers that are
actually marked on the sheet (verified by eye and with an independent
colour-based ink measurement, never taken from the grader's own output) and the
grade that follows from the version's answer key (`config_V<n>.json`).
"""
import asyncio
import io
import json
import time
import zipfile
from io import BytesIO
from pathlib import Path

import pytest
from fastapi import UploadFile

from grader import Grader
from main import grade_endpoint, grade_progress_endpoint, grade_result_endpoint

FIXTURES_DIR = Path(__file__).parent / "fixtures" / "real_scans"
MANIFEST = json.loads((FIXTURES_DIR / "manifest.json").read_text())["images"]

EXPECTED_QUESTIONS = 30
EXPECTED_CHOICES = 4
LETTERS = ["A", "B", "C", "D"]


def _config(version: int) -> dict:
    raw = json.loads((FIXTURES_DIR / f"config_V{version}.json").read_text())["correct_answers"]
    return {int(question): answer for question, answer in raw.items()}


@pytest.fixture(scope="module")
def grader():
    return Grader(debug=False)


def test_fixture_set_is_large_and_covers_every_version():
    assert len(MANIFEST) >= 50
    assert {entry["version"] for entry in MANIFEST.values()} == {1, 2, 3, 4, 5}
    for name in MANIFEST:
        assert (FIXTURES_DIR / name).is_file(), name


@pytest.mark.parametrize("image_name", sorted(MANIFEST))
def test_real_scan_boxes_selections_and_grade(grader, image_name):
    expected = MANIFEST[image_name]
    result = grader.grade(image_name, (FIXTURES_DIR / image_name).read_bytes(), _config(expected["version"]))

    assert result.total_questions == EXPECTED_QUESTIONS
    assert len(result.per_question) == EXPECTED_QUESTIONS
    for question_result in result.per_question:
        assert list(question_result.confidences) == LETTERS

    wrong = {
        question_result.question: (question_result.selected, expected["expected_answers"][str(question_result.question)])
        for question_result in result.per_question
        if question_result.selected != expected["expected_answers"][str(question_result.question)]
    }
    assert not wrong, f"{image_name}: (detected, expected) per question: {wrong}"

    assert result.correct_count == expected["expected_grade"]["correct_count"]
    assert result.score_percent == expected["expected_grade"]["score_percent"]


@pytest.mark.parametrize("image_name", sorted(MANIFEST))
def test_real_scan_no_box_is_close_to_the_fill_threshold(grader, image_name):
    """Selections must not hinge on a box sitting right at the 0.5 threshold."""
    expected = MANIFEST[image_name]
    result = grader.grade(image_name, (FIXTURES_DIR / image_name).read_bytes(), _config(expected["version"]))

    borderline = [
        (question_result.question, letter, round(confidence, 2))
        for question_result in result.per_question
        for letter, confidence in question_result.confidences.items()
        if 0.45 <= confidence <= 0.55
    ]
    assert not borderline, f"{image_name}: borderline boxes {borderline}"


def test_grading_endpoint_end_to_end_on_real_scans(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    version = 1
    images = sorted(name for name, entry in MANIFEST.items() if entry["version"] == version)[:3]

    async def run():
        uploads = [
            UploadFile(filename=Path(name).name, file=BytesIO((FIXTURES_DIR / name).read_bytes()))
            for name in images
        ]
        config = UploadFile(
            filename="config.json", file=BytesIO((FIXTURES_DIR / f"config_V{version}.json").read_bytes())
        )
        job_id = (await grade_endpoint(uploads, config, 0.5))["job_id"]

        deadline = time.time() + 120
        while True:
            progress = await grade_progress_endpoint(job_id)
            if progress["status"] in ("done", "error"):
                break
            assert time.time() < deadline, "grading job did not finish in time"
            await asyncio.sleep(0.2)
        assert progress["status"] == "done", progress
        assert progress["processed"] == progress["total"] == len(images)
        assert progress["failed_images"] == []

        response = await grade_result_endpoint(job_id)
        return b"".join([chunk async for chunk in response.body_iterator])

    archive = zipfile.ZipFile(io.BytesIO(asyncio.run(run())))
    names = archive.namelist()
    assert "Grades.xlsx" in names
    assert sum(name.startswith("debug_results/") for name in names) == len(images)

    import pandas as pd

    grades = pd.read_excel(io.BytesIO(archive.read("Grades.xlsx")), sheet_name="Grades")
    assert len(grades) == len(images)
    for _, row in grades.iterrows():
        expected = MANIFEST[f"V{version}/{row['Candidate']}"]
        assert row["Grade"] == pytest.approx(expected["expected_grade"]["score_percent"])
        extended = json.loads(row["Extended result"])
        selected = {str(q["question"]): q["selected"] for q in extended["per_question"]}
        assert selected == expected["expected_answers"]
