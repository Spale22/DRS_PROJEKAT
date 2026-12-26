"""Deterministic heuristic for evaluating fishing suitability based on weather conditions."""

from dataclasses import dataclass
from enum import Enum
from math import isfinite

FORMULA_VERSION = 1
TEMPERATURE_WEIGHT = 0.40
WIND_WEIGHT = 0.35
PRESSURE_WEIGHT = 0.25


class SuitabilityCategory(str, Enum):
    UNFAVORABLE = "unfavorable"
    MODERATE = "moderate"
    FAVORABLE = "favorable"


@dataclass(frozen=True)
class Suitability:
    score: float
    category: SuitabilityCategory
    recommendation: str
    temperature_score: float
    wind_score: float
    pressure_score: float
    formula_version: int = FORMULA_VERSION


def classify_suitability(score: float) -> SuitabilityCategory:
    if not isfinite(score) or not 0 <= score <= 100:
        raise ValueError("Suitability score must be between 0 and 100.")
    if score < 40:
        return SuitabilityCategory.UNFAVORABLE
    if score < 70:
        return SuitabilityCategory.MODERATE
    return SuitabilityCategory.FAVORABLE


def calculate_suitability(t: float, v: float, p: float) -> Suitability:
    """Use mean temperature (C), maximum hourly wind (km/h), pressure range (hPa)."""
    if (
        any(
            isinstance(x, bool) or not isinstance(x, (int, float)) or not isfinite(x)
            for x in (t, v, p)
        )
        or v < 0
        or p < 0
    ):
        raise ValueError(
            "Weather inputs must be finite; wind and pressure range nonnegative."
        )

    temperature = max(0.0, 100 - 6 * max(15 - t, 0, t - 25) - 2 * max(5 - t, 0, t - 35))
    wind = max(0.0, 100 - 10 * max(0, v - 10))
    pressure = max(0.0, min(100.0, 100 * (8 - p) / 5))
    score = min(
        100.0,
        TEMPERATURE_WEIGHT * temperature
        + WIND_WEIGHT * wind
        + PRESSURE_WEIGHT * pressure,
    )
    category = classify_suitability(score)
    weakest = min(
        (
            (temperature, "temperature"),
            (wind, "wind"),
            (pressure, "pressure stability"),
        ),
        key=lambda item: item[0],
    )[1]
    advice = {
        SuitabilityCategory.UNFAVORABLE: "Consider another day.",
        SuitabilityCategory.MODERATE: "Plan a flexible fishing trip.",
        SuitabilityCategory.FAVORABLE: "Conditions are favorable by this heuristic.",
    }[category]
    if min(temperature, wind, pressure) < 100:
        advice += f" Pay particular attention to {weakest}."
    return Suitability(score, category, advice, temperature, wind, pressure)
