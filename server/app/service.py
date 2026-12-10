import asyncio
import json
import os
import uuid
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from io import BytesIO
from typing import Dict, List, Optional, Tuple

import pandas as pd
from fastapi import UploadFile, HTTPException

from app.config_loader import load_config_from_json_bytes
from app.grader import Grader
from app.models import GradeResult, ScoringPolicy
from app.scoring import DEFAULT_POLICY, resolve_scoring

grader = Grader(debug=True)

RESULTS_SCHEMA_VERSION = 1


@dataclass
class JobState:
    status: str = "pending"  # pending -> running -> done | error
    processed: int = 0
    total: int = 0
    error: Optional[str] = None
    failed_images: List[str] = field(default_factory=list)
    zip_bytes: Optional[bytes] = None


_jobs: Dict[str, JobState] = {}
# Keeps references to background tasks so they are not garbage-collected mid-run.
_background_tasks: Dict[str, asyncio.Task] = {}


def get_job(job_id: str) -> Optional[JobState]:
    return _jobs.get(job_id)


def delete_job(job_id: str) -> None:
    _jobs.pop(job_id, None)
    _background_tasks.pop(job_id, None)


async def start_grading_job(
    list_of_images: List[UploadFile],
    config_json: UploadFile,
    fill_threshold: float = 0.5,
    scoring_mode: Optional[str] = None,
    wrong_penalty: Optional[float] = None,
    points_per_question: Optional[float] = None,
) -> str:
    """Reads all uploads into memory, validates the config, and schedules a
    background job that reports progress via `get_job`."""
    config_bytes = await config_json.read()
    try:
        configuration_file = load_config_from_json_bytes(config_bytes)
    except Exception as e:
        print(f"[DEBUG]The provided configuration file is invalid: {e}")
        raise HTTPException(status_code=400, detail=f"The configuration file could not be read ({e}). Please upload a valid JSON configuration.")

    try:
        scoring = resolve_scoring(configuration_file.scoring, scoring_mode, wrong_penalty, points_per_question)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))

    images_data: List[Tuple[str, bytes]] = []
    for image in list_of_images:
        images_data.append((image.filename or "unnamed_image", await image.read()))

    job_id = uuid.uuid4().hex
    _jobs[job_id] = JobState(status="pending", total=len(images_data))
    task = asyncio.create_task(
        _run_grading_job(job_id, images_data, configuration_file.correct_answers, fill_threshold, scoring)
    )
    _background_tasks[job_id] = task
    return job_id


async def _run_grading_job(
    job_id: str,
    images_data: List[Tuple[str, bytes]],
    correct_answers,
    fill_threshold: float,
    scoring: Optional[ScoringPolicy] = None,
) -> None:
    job = _jobs[job_id]
    job.status = "running"

    list_of_results = []
    graded: List[Tuple[str, GradeResult]] = []
    failed_images: List[str] = []
    failed_details: List[dict] = []
    for filename, image_bytes in images_data:
        try:
            result = await asyncio.to_thread(
                grader.grade,
                filename,
                image_bytes,
                correct_answers,
                fill_threshold=fill_threshold,
                scoring=scoring,
            )
            list_of_results.append(
                {
                    "Candidate": filename,
                    "Grade": result.score_percent,
                    "Extended result": json.dumps(result.model_dump()),
                    "Points": result.awarded_points,
                    "Max points": result.max_points,
                })
            graded.append((filename, result))
        except Exception as e:
            print(f"[DEBUG]Error encountered for image={filename}: {e}")
            failed_images.append(f"{filename} ({e})")
            failed_details.append({"filename": filename, "reason": str(e)})
        finally:
            job.processed += 1

    if not list_of_results:
        job.status = "error"
        job.error = (
            "None of the uploaded images could be graded. "
            + (
                f"Details: {'; '.join(failed_images)}"
                if failed_images
                else "Please check that the images clearly show the answer grid and match the uploaded configuration."
            )
        )
        return

    try:
        results_payload = build_results_payload(
            graded,
            failed_details,
            correct_answers,
            fill_threshold,
            "./debug_results",
            scoring,
        )
        zip_bytes = build_zip_bytes(list_of_results, "./debug_results", results_payload)
        clear_files_from_directory("./debug_results")
    except Exception as e:
        print(f"[DEBUG]Failed to build the results archive: {e}")
        job.status = "error"
        job.error = f"Grading finished but the results file could not be built ({e}). Please try again."
        return

    job.zip_bytes = zip_bytes
    job.failed_images = failed_images
    job.status = "done"

def clear_files_from_directory(folder_path: str):
    if not os.path.exists(folder_path):
        print(f"[DEBUG]Error: Directory not found at {folder_path}")
        return

    for item_name in os.listdir(folder_path):
        item_path = os.path.join(folder_path, item_name)
        try:
            if os.path.isfile(item_path):
                os.remove(item_path)
        except Exception as e:
            print(f"[DEBUG]Failed to delete {item_path}. Reason: {e}")

def _normalise_answer(answer) -> List[str]:
    return sorted([answer] if isinstance(answer, str) else answer)


def build_results_payload(
    graded: List[Tuple[str, GradeResult]],
    failed_details: List[dict],
    correct_answers: Dict[int, object],
    fill_threshold: float,
    debug_results_directory: str,
    scoring: Optional[ScoringPolicy] = None,
) -> dict:
    """Machine-readable description of a batch (`results.json`), consumed by the results viewer.

    New top-level fields may be added without bumping `schema_version`; it only changes on breaking changes."""
    policy = scoring or DEFAULT_POLICY
    candidates = []
    for filename, result in graded:
        debug_path = os.path.join(debug_results_directory, filename)
        per_question = []
        for question in result.per_question:
            answer = correct_answers.get(question.question)
            per_question.append({
                "question": question.question,
                "selected": list(question.selected),
                "is_correct": question.is_correct,
                "awarded_points": question.awarded_points,
                "max_points": question.max_points,
                "correct_answers": _normalise_answer(answer) if answer is not None else None,
                "confidences": dict(question.confidences),
            })
        candidates.append({
            "candidate": filename,
            "grade": result.score_percent,
            "correct_count": result.correct_count,
            "total_questions": result.total_questions,
            "awarded_points": result.awarded_points,
            "max_points": result.max_points,
            "per_question": per_question,
            "debug_image": f"debug_results/{filename}" if os.path.isfile(debug_path) else None,
        })

    return {
        "schema_version": RESULTS_SCHEMA_VERSION,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "fill_threshold": fill_threshold,
        "scoring": {
            "mode": policy.mode,
            "wrong_penalty": policy.wrong_penalty,
            "points_per_question": policy.points_per_question,
            "points": {str(q): p for q, p in sorted(policy.points.items())},
        },
        "answer_key": {str(q): _normalise_answer(a) for q, a in sorted(correct_answers.items())},
        "candidates": candidates,
        "failed_images": failed_details,
    }


def build_zip_bytes(
    list_of_results: list[dict],
    debug_results_directory: str,
    results_payload: Optional[dict] = None,
) -> bytes:
    df = pd.DataFrame(list_of_results)
    df_sorted_by_grade = df.sort_values(by=["Grade"], ascending=False)

    excel_bytes = BytesIO()
    with pd.ExcelWriter(excel_bytes, engine="openpyxl") as writer:
        df_sorted_by_grade.to_excel(writer, index=False, sheet_name="Grades")
    excel_bytes.seek(0)

    zip_buffer = BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zipf:

        # Add Excel file
        zipf.writestr("Grades.xlsx", excel_bytes.getvalue())

        if results_payload is not None:
            zipf.writestr("results.json", json.dumps(results_payload, ensure_ascii=False))

        # Add all images
        if os.path.isdir(debug_results_directory):
            for filename in os.listdir(debug_results_directory):
                file_path = os.path.join(debug_results_directory, filename)
                if os.path.isfile(file_path):
                    zipf.write(file_path, arcname=f"debug_results/{filename}")

    return zip_buffer.getvalue()
