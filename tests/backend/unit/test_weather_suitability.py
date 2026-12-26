import pytest

from backend.domain.weather import (
    SuitabilityCategory,
    calculate_suitability,
    classify_suitability,
)


@pytest.mark.parametrize(
    "t,v,p,expected",
    [
        (20, 10, 3, 100),
        (20, 15, 4, 77.5),
        (5, 20, 8, 16),
        (0, 10, 3, 60),
        (40, 20, 3, 25),
    ],
)
def test_reference_examples(t, v, p, expected):
    assert calculate_suitability(t, v, p).score == pytest.approx(expected)


@pytest.mark.parametrize(
    "score,category",
    [
        (0, SuitabilityCategory.UNFAVORABLE),
        (39.999, SuitabilityCategory.UNFAVORABLE),
        (40, SuitabilityCategory.MODERATE),
        (69.999, SuitabilityCategory.MODERATE),
        (70, SuitabilityCategory.FAVORABLE),
        (100, SuitabilityCategory.FAVORABLE),
    ],
)
def test_category_uses_raw_score(score, category):
    assert classify_suitability(score) == category


@pytest.mark.parametrize("t,score", [(5, 40), (15, 100), (25, 100), (35, 40)])
def test_temperature_boundaries(t, score):
    assert calculate_suitability(t, 10, 3).temperature_score == score


@pytest.mark.parametrize("v,score", [(0, 100), (10, 100), (15, 50), (20, 0)])
def test_wind_boundaries(v, score):
    assert calculate_suitability(20, v, 3).wind_score == score


@pytest.mark.parametrize("p,score", [(0, 100), (3, 100), (4, 80), (8, 0)])
def test_pressure_boundaries(p, score):
    assert calculate_suitability(20, 10, p).pressure_score == score


@pytest.mark.parametrize(
    "args",
    [
        (None, 10, 3),
        (float("nan"), 10, 3),
        (20, float("inf"), 3),
        (20, -1, 3),
        (20, 10, -1),
        (True, 10, 3),
    ],
)
def test_invalid_inputs(args):
    with pytest.raises(ValueError):
        calculate_suitability(*args)


def test_monotonicity_outside_optimum():
    assert calculate_suitability(0, 10, 3).score < calculate_suitability(5, 10, 3).score
    assert (
        calculate_suitability(40, 10, 3).score < calculate_suitability(35, 10, 3).score
    )
    assert (
        calculate_suitability(20, 19, 3).score < calculate_suitability(20, 15, 3).score
    )
    assert (
        calculate_suitability(20, 10, 7).score < calculate_suitability(20, 10, 4).score
    )
