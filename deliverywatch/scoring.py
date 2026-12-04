"""Feature validation and version-specific scoring used by all serving paths."""
import math

from pydantic import BaseModel, ConfigDict, Field

from deliverywatch.training import probabilities


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    approval_weekday: float = Field(ge=0, le=6)
    days_to_promise: float = Field(ge=0)
    item_count: float | None = Field(default=None, ge=0)
    basket_value: float | None = Field(default=None, ge=0)
    freight_value: float | None = Field(default=None, ge=0)
    customer_state: str | None = Field(default=None, pattern=r"^[A-Z]{2}$")


def predict_version(registry, version, rows):
    validated = [Inputs.model_validate(row).model_dump() for row in rows]
    model = registry.load(str(version))
    scores = [float(score) for score in probabilities(model, validated)]
    if any(not math.isfinite(score) or not 0 <= score <= 1 for score in scores):
        raise ValueError("Invalid probability")
    return scores


def explain_score(registry, version, features, probability):
    """Compare against a one-field reference for the recorded model version."""
    reference = registry.read_artifact(version, "manifest.json")["example"]["input"]
    alternatives = [
        {**features, column: value} for column, value in reference.items()
    ]
    scores = predict_version(registry, version, alternatives)
    contributions = [
        {"feature": column, "value": features[column], "reference": reference[column],
         "delta": probability - alternative}
        for column, alternative in zip(reference, scores)
    ]
    return sorted(contributions, key=lambda row: -abs(row["delta"]))[:4]
