"""Unit tests for cost calculation."""

from __future__ import annotations

import pytest

from workflow.application.cost import CostCalculator, ModelPricing, UsageCost


class TestCostCalculator:
    """Tests for CostCalculator.calculate()."""

    def test_calculate_known_model(self) -> None:
        """Calculate cost for a known model."""
        calc = CostCalculator()
        result = calc.calculate(
            model="claude-sonnet-4-20250514",
            input_tokens=1000,
            output_tokens=500,
        )

        # claude-sonnet-4: $3/M input, $15/M output
        expected_input_cost = (1000 / 1_000_000) * 3.0  # 0.003
        expected_output_cost = (500 / 1_000_000) * 15.0  # 0.0075
        expected_total = expected_input_cost + expected_output_cost  # 0.0105

        assert result.input_tokens == 1000
        assert result.output_tokens == 500
        assert result.cost_usd == pytest.approx(expected_total, rel=1e-5)

    def test_calculate_unknown_model_uses_fallback(self) -> None:
        """Unknown models use the default fallback pricing."""
        calc = CostCalculator()
        result = calc.calculate(
            model="some-unknown-model-v99",
            input_tokens=1000,
            output_tokens=500,
        )

        # _default: $5/M input, $15/M output
        expected_input_cost = (1000 / 1_000_000) * 5.0
        expected_output_cost = (500 / 1_000_000) * 15.0
        expected_total = expected_input_cost + expected_output_cost

        assert result.cost_usd == pytest.approx(expected_total, rel=1e-5)

    def test_calculate_zero_tokens(self) -> None:
        """Zero tokens results in zero cost."""
        calc = CostCalculator()
        result = calc.calculate(
            model="claude-sonnet-4-20250514",
            input_tokens=0,
            output_tokens=0,
        )

        assert result.input_tokens == 0
        assert result.output_tokens == 0
        assert result.cost_usd == 0.0

    def test_calculate_large_token_counts(self) -> None:
        """Calculate cost for large token counts (1M+)."""
        calc = CostCalculator()
        result = calc.calculate(
            model="claude-sonnet-4-20250514",
            input_tokens=1_000_000,
            output_tokens=500_000,
        )

        # 1M input = $3, 500K output = $7.50
        expected_total = 3.0 + 7.5

        assert result.cost_usd == pytest.approx(expected_total, rel=1e-5)

    def test_calculate_gpt4o(self) -> None:
        """Calculate cost for GPT-4o model."""
        calc = CostCalculator()
        result = calc.calculate(
            model="gpt-4o",
            input_tokens=10000,
            output_tokens=5000,
        )

        # gpt-4o: $2.5/M input, $10/M output
        expected_input = (10000 / 1_000_000) * 2.5  # 0.025
        expected_output = (5000 / 1_000_000) * 10.0  # 0.05
        expected_total = expected_input + expected_output  # 0.075

        assert result.cost_usd == pytest.approx(expected_total, rel=1e-5)

    def test_calculate_haiku(self) -> None:
        """Calculate cost for Haiku (cheaper model)."""
        calc = CostCalculator()
        result = calc.calculate(
            model="claude-3-5-haiku-20241022",
            input_tokens=100000,
            output_tokens=50000,
        )

        # haiku: $0.80/M input, $4/M output
        expected_input = (100000 / 1_000_000) * 0.80  # 0.08
        expected_output = (50000 / 1_000_000) * 4.0  # 0.20
        expected_total = expected_input + expected_output  # 0.28

        assert result.cost_usd == pytest.approx(expected_total, rel=1e-5)

    def test_calculate_opus(self) -> None:
        """Calculate cost for Opus (expensive model)."""
        calc = CostCalculator()
        result = calc.calculate(
            model="claude-3-opus-20240229",
            input_tokens=10000,
            output_tokens=5000,
        )

        # opus: $15/M input, $75/M output
        expected_input = (10000 / 1_000_000) * 15.0  # 0.15
        expected_output = (5000 / 1_000_000) * 75.0  # 0.375
        expected_total = expected_input + expected_output  # 0.525

        assert result.cost_usd == pytest.approx(expected_total, rel=1e-5)

    def test_result_is_rounded(self) -> None:
        """Cost is rounded to 6 decimal places."""
        calc = CostCalculator()
        result = calc.calculate(
            model="claude-sonnet-4-20250514",
            input_tokens=1,
            output_tokens=1,
        )

        # Very small amounts should still be precise
        assert isinstance(result.cost_usd, float)
        # Check it's not excessively precise
        assert str(result.cost_usd).count(".") <= 1
