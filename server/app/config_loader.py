import json

from pydantic import ValidationError

from app.models import GradeRequestConfig
from app.scoring import format_validation_error

def load_config_from_json_bytes(data: bytes) -> GradeRequestConfig:
    parsed = json.loads(data.decode("utf-8"))
    try:
        return GradeRequestConfig(**parsed)
    except ValidationError as error:
        raise ValueError(format_validation_error(error)) from error
