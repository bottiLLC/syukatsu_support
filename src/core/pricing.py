# Copyright (C) 2026 合同会社ぼっち (bottiLLC)
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.

"""
料金モデルの定義とコスト計算ロジック。

このモジュールには、OpenAIモデルの料金構造とテーブルが含まれており、
トークン使用量に基づくコスト見積もりに使用されます。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Final


@dataclass(frozen=True)
class ModelPricing:
    """
    OpenAIモデルの料金構造（100万トークンあたり）。

    料金定数の誤った変更を防ぐため、このクラスはイミュータブル（不変）です。

    Attributes:
        input_price (float): 100万入力トークンあたりのコスト（USD）。
        output_price (float): 100万出力トークンあたりのコスト（USD）。
        cached_input_price (float): 100万キャッシュ済み入力トークンあたりのコスト（USD）。
                                    未定義の場合はデフォルトで0.0になります。
    """

    input_price: float
    output_price: float
    cached_input_price: float = 0.0
    long_context_threshold: int | None = None
    long_context_input_multiplier: float = 1.0
    long_context_output_multiplier: float = 1.0


CACHE_WRITE_30M_MULTIPLIER: Final[float] = 1.25
CACHE_WRITE_12H_MULTIPLIER: Final[float] = 2.5

JPY_PER_USD: Final[float] = 160.0
DEFAULT_BUDGET_JPY: Final[float] = 300.0
ASTRA_BUDGET_JPY: Final[float] = 1_500.0
MIN_MAX_OUTPUT_TOKENS: Final[int] = 16
MODEL_MAX_OUTPUT_TOKENS: Final[int] = 128_000

# 'Standard' ティアに基づく料金テーブル（不変マッピング）
PRICING_TABLE: Final[MappingProxyType[str, ModelPricing]] = MappingProxyType(
    {
        # GPT-6.3 / GPT-6.2 / GPT-6.1 / GPT-6 Series (Official)
        "gpt-6.3-astra": ModelPricing(
            input_price=8.00,
            output_price=40.00,
            cached_input_price=0.40,
            long_context_threshold=272_000,
            long_context_input_multiplier=2.0,
            long_context_output_multiplier=1.5,
        ),
        "gpt-6.2-sol": ModelPricing(
            input_price=2.00,
            output_price=10.00,
            cached_input_price=0.10,
            long_context_threshold=272_000,
            long_context_input_multiplier=2.0,
            long_context_output_multiplier=1.5,
        ),
        "gpt-6.1-terra": ModelPricing(
            input_price=1.00,
            output_price=5.00,
            cached_input_price=0.05,
            long_context_threshold=272_000,
            long_context_input_multiplier=2.0,
            long_context_output_multiplier=1.5,
        ),
        "gpt-6-luna": ModelPricing(
            input_price=0.10,
            output_price=0.50,
            cached_input_price=0.01,
            long_context_threshold=272_000,
            long_context_input_multiplier=2.0,
            long_context_output_multiplier=1.5,
        ),
        # Legacy / Compatibility Series
        "gpt-6.2-astra": ModelPricing(
            input_price=8.00,
            output_price=40.00,
            cached_input_price=0.40,
            long_context_threshold=272_000,
            long_context_input_multiplier=2.0,
            long_context_output_multiplier=1.5,
        ),
        "gpt-6-astra": ModelPricing(
            input_price=10.00,
            output_price=50.00,
            cached_input_price=1.00,
            long_context_threshold=272_000,
            long_context_input_multiplier=2.0,
            long_context_output_multiplier=1.5,
        ),
        "gpt-6.1-sol": ModelPricing(
            input_price=2.00,
            output_price=10.00,
            cached_input_price=0.10,
            long_context_threshold=272_000,
            long_context_input_multiplier=2.0,
            long_context_output_multiplier=1.5,
        ),
        "gpt-5.6-sol": ModelPricing(
            input_price=5.00,
            output_price=30.00,
            cached_input_price=0.50,
            long_context_threshold=272_000,
            long_context_input_multiplier=2.0,
            long_context_output_multiplier=1.5,
        ),
        "gpt-5.6-terra": ModelPricing(
            input_price=2.00,
            output_price=12.00,
            cached_input_price=0.20,
            long_context_threshold=272_000,
            long_context_input_multiplier=2.0,
            long_context_output_multiplier=1.5,
        ),
        "gpt-5.6-luna": ModelPricing(
            input_price=0.20,
            output_price=1.20,
            cached_input_price=0.02,
            long_context_threshold=272_000,
            long_context_input_multiplier=2.0,
            long_context_output_multiplier=1.5,
        ),
        "gpt-5.4-pro": ModelPricing(
            input_price=30.00,
            output_price=180.00,
            cached_input_price=0.0,
            long_context_threshold=272_000,
            long_context_input_multiplier=2.0,
            long_context_output_multiplier=1.5,
        ),
        "gpt-5.4": ModelPricing(
            input_price=2.50,
            output_price=15.00,
            cached_input_price=0.25,
            long_context_threshold=272_000,
            long_context_input_multiplier=2.0,
            long_context_output_multiplier=1.5,
        ),
    }
)


def calculate_max_output_tokens(model_name: str, *, jpy_per_usd: float = JPY_PER_USD) -> int:
    """モデル単価・予算上限（通常300円 / Astra 1,500円、1ドル160円換算）とモデル上限(128,000)から max_output_tokens を算出します。"""
    if not math.isfinite(jpy_per_usd) or jpy_per_usd <= 0:
        raise ValueError("jpy_per_usd must be positive and finite")
    budget_jpy = ASTRA_BUDGET_JPY if "astra" in model_name.lower() else DEFAULT_BUDGET_JPY
    pricing = PRICING_TABLE.get(model_name)
    if pricing is None or pricing.output_price <= 0:
        return MODEL_MAX_OUTPUT_TOKENS
    budget_usd = budget_jpy / jpy_per_usd
    budget_tokens = int((budget_usd / pricing.output_price) * 1_000_000)
    return max(MIN_MAX_OUTPUT_TOKENS, min(MODEL_MAX_OUTPUT_TOKENS, budget_tokens))


class CostCalculator:
    """Provides methods for calculating API usage costs."""

    @staticmethod
    def calculate(model_name: str, usage_event: Any) -> str:
        """
        Calculates the estimated cost in USD based on a StreamUsage event or object
        that holds usage statistics.
        """
        # Fallback handling strings just in case
        if isinstance(usage_event, str):
            return f"Cost: $0.00000 | {usage_event}"

        try:
            # We expect a StreamUsage object which has our defined keys
            prompt_tokens = getattr(usage_event, "input_tokens", 0) or 0
            completion_tokens = getattr(usage_event, "output_tokens", 0) or 0
            cached_tokens = getattr(usage_event, "cached_tokens", 0) or 0
            cache_write_total = getattr(usage_event, "cache_write_tokens", 0) or 0
            cache_write_30m = getattr(usage_event, "cache_write_30m_tokens", 0) or 0
            cache_write_12h = getattr(usage_event, "cache_write_12h_tokens", 0) or 0

            if cache_write_30m == 0 and cache_write_12h == 0 and cache_write_total > 0:
                cache_write_30m = cache_write_total
            effective_write_total = cache_write_30m + cache_write_12h

            pricing = PRICING_TABLE.get(model_name)
            if not pricing:
                return f"Cost: Unknown Model ({model_name})"

            # Prevent double charging for cached reads and cache writes
            uncached_prompt_tokens = max(0, prompt_tokens - cached_tokens - effective_write_total)

            if pricing.long_context_threshold is not None and prompt_tokens > pricing.long_context_threshold:
                input_rate = pricing.input_price * pricing.long_context_input_multiplier
                cached_rate = pricing.cached_input_price * pricing.long_context_input_multiplier
                output_rate = pricing.output_price * pricing.long_context_output_multiplier
            else:
                input_rate = pricing.input_price
                cached_rate = pricing.cached_input_price
                output_rate = pricing.output_price

            cost = (
                (uncached_prompt_tokens / 1_000_000) * input_rate
                + (cached_tokens / 1_000_000) * cached_rate
                + (cache_write_30m / 1_000_000) * (input_rate * CACHE_WRITE_30M_MULTIPLIER)
                + (cache_write_12h / 1_000_000) * (input_rate * CACHE_WRITE_12H_MULTIPLIER)
                + (completion_tokens / 1_000_000) * output_rate
            )

            if effective_write_total > 0:
                return (
                    f"Cost: ${cost:.5f} | In: {prompt_tokens} "
                    f"(Cache: {cached_tokens}, Write: {effective_write_total}) | Out: {completion_tokens}"
                )
            return f"Cost: ${cost:.5f} | In: {prompt_tokens} (Cache: {cached_tokens}) | Out: {completion_tokens}"

        except AttributeError:
            return "Cost: Data Unreadable"
        except Exception as e:
            return f"Cost Error: {e!s}"
