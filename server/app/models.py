from typing import Annotated, Dict, List, Literal, Optional, Union
from pydantic import BaseModel, ConfigDict, Field

Letter = Literal["A","B","C","D","E","F"]

ScoringMode = Literal["all_or_nothing", "partial"]

class ScoringPolicy(BaseModel):
    """How a question is turned into points. The defaults are the historical all-or-nothing behaviour."""
    model_config = ConfigDict(extra="forbid")

    mode: ScoringMode = "all_or_nothing"
    # Weight of each wrongly selected option in "partial" mode (0 = ignore wrong extras, 1 = strict)
    wrong_penalty: float = Field(default=1.0, ge=0.0, le=1.0, allow_inf_nan=False)
    points_per_question: float = Field(default=1.0, gt=0.0, le=1000.0, allow_inf_nan=False)
    # Per-question overrides keyed by question number
    points: Dict[int, Annotated[float, Field(gt=0.0, le=1000.0, allow_inf_nan=False)]] = Field(default_factory=dict)

class GradeRequestConfig(BaseModel):
    # Each question may have one or multiple correct answers
    correct_answers: Dict[int, Union[Letter, List[Letter]]]
    scoring: Optional[ScoringPolicy] = None

class BoxResult(BaseModel):
    question: int
    selected: List[Letter] = Field(default_factory=list)
    # True only for full credit; None when the question has no entry in the configuration
    is_correct: Optional[bool] = None
    awarded_points: Optional[float] = None
    max_points: Optional[float] = None
    confidences: Dict[Letter, float] = Field(default_factory=dict)

class GradeResult(BaseModel):
    total_questions: int
    # Number of questions answered with full credit
    correct_count: int
    # Derived from points: awarded_points / max_points * 100
    score_percent: float
    awarded_points: float = 0.0
    max_points: float = 0.0
    per_question: List[BoxResult]
    debug: Optional[Dict] = None
