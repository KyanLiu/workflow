"""Cost calculation for LLM usage."""

from __future__ import annotations

from dataclasses import dataclass
from typing import ClassVar


@dataclass(frozen=True)
class ModelPricing:
    """Pricing per million tokens for a model."""

    input_per_million: float
    output_per_million: float


@dataclass(frozen=True)
class UsageCost:
    """Calculated cost for a single usage."""

    input_tokens: int
    output_tokens: int
    cost_usd: float


class CostCalculator:
    """
    Calculate costs for LLM API usage.

    Pricing is per million tokens. Models not in the registry
    use a conservative fallback estimate.
    """

    # Pricing as of late 2024 / early 2025
    PRICING: ClassVar[dict[str, ModelPricing]] = {
        # Anthropic
        "claude-sonnet-4-20250514": ModelPricing(3.0, 15.0),
        "claude-3-5-sonnet-20241022": ModelPricing(3.0, 15.0),
        "claude-3-5-haiku-20241022": ModelPricing(0.80, 4.0),
        "claude-3-opus-20240229": ModelPricing(15.0, 75.0),
        # OpenAI
        "gpt-4o": ModelPricing(2.5, 10.0),
        "gpt-4o-mini": ModelPricing(0.15, 0.60),
        "gpt-4-turbo": ModelPricing(10.0, 30.0),
        # Fallback
        "_default": ModelPricing(5.0, 15.0),
    }

    def calculate(
        self,
        model: str,
        input_tokens: int,
        output_tokens: int,
    ) -> UsageCost:
        """
        Calculate the cost for a given usage.

        Args:
            model: The model name (e.g., 'claude-sonnet-4-20250514')
            input_tokens: Number of input tokens
            output_tokens: Number of output tokens

        Returns:
            UsageCost with token counts and calculated cost
        """
        pricing = self.PRICING.get(model, self.PRICING["_default"])

        input_cost = (input_tokens / 1_000_000) * pricing.input_per_million
        output_cost = (output_tokens / 1_000_000) * pricing.output_per_million
        total_cost = input_cost + output_cost

        return UsageCost(
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            cost_usd=round(total_cost, 6),
        )
