from typing import Iterable, Optional, Tuple

from pydantic import ValidationError

from app.models import ScoringPolicy

DEFAULT_POLICY = ScoringPolicy()


def format_validation_error(error: ValidationError) -> str:
    """Short, user-facing text for the first problems of a pydantic validation error."""
    problems = []
    for item in error.errors()[:3]:
        location = ".".join(str(part) for part in item["loc"])
        problems.append(f"{location}: {item['msg']}" if location else item["msg"])
    return "; ".join(problems)


def resolve_scoring(
    config_policy: Optional[ScoringPolicy],
    mode: Optional[str] = None,
    wrong_penalty: Optional[float] = None,
    points_per_question: Optional[float] = None,
) -> ScoringPolicy:
    """Merges the policy of the config file with optional form values; a form value wins over the config."""
    merged = (config_policy or DEFAULT_POLICY).model_dump()
    overrides = {
        "mode": mode,
        "wrong_penalty": wrong_penalty,
        "points_per_question": points_per_question,
    }
    merged.update({key: value for key, value in overrides.items() if value is not None})
    try:
        return ScoringPolicy.model_validate(merged)
    except ValidationError as error:
        raise ValueError(f"The scoring options are invalid ({format_validation_error(error)}).") from error


def max_points_for(policy: ScoringPolicy, question: int) -> float:
    return policy.points.get(question, policy.points_per_question)


def score_question(
    selected: Iterable[str],
    correct: Iterable[str],
    policy: ScoringPolicy,
    question: int,
) -> Tuple[float, float, bool]:
    """Returns (awarded points, maximum points, full credit?) for one configured question."""
    selected_set = set(selected)
    correct_set = set(correct)
    max_points = max_points_for(policy, question)
    full_credit = selected_set == correct_set

    # Single-answer questions stay binary even in partial mode.
    if policy.mode == "partial" and len(correct_set) > 1 and not full_credit:
        hits = len(selected_set & correct_set)
        wrong = len(selected_set - correct_set)
        fraction = (hits - policy.wrong_penalty * wrong) / len(correct_set)
        awarded = round(max_points * min(max(fraction, 0.0), 1.0), 2)
    else:
        awarded = max_points if full_credit else 0.0

    return awarded, max_points, full_credit
