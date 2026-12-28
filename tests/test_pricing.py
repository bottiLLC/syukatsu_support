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

from dataclasses import FrozenInstanceError

import pytest

from src.core.pricing import PRICING_TABLE, CostCalculator, ModelPricing
from src.models import StreamUsage

# --- Test Cases: ModelPricing Dataclass ---


class TestModelPricing:
    def test_model_pricing_structure(self) -> None:
        """[構造] ModelPricing の属性を検証します。"""
        pricing = ModelPricing(input_price=1.0, output_price=2.0, cached_input_price=0.5)

        assert pricing.input_price == 1.0
        assert pricing.output_price == 2.0
        assert pricing.cached_input_price == 0.5

    def test_model_pricing_immutability(self) -> None:
        """[構造] ModelPricing がイミュータブル（凍結状態）であることを検証します。"""
        pricing = ModelPricing(input_price=1.0, output_price=2.0)

        # Should raise FrozenInstanceError when trying to modify
        with pytest.raises(FrozenInstanceError):
            pricing.input_price = 5.0  # type: ignore

    def test_default_cached_price(self) -> None:
        """[デフォルト値] 指定がない場合、cached_input_price がデフォルトで 0.0 になることを検証します。"""
        pricing = ModelPricing(input_price=10.0, output_price=20.0)
        assert pricing.cached_input_price == 0.0


# --- Test Cases: PRICING_TABLE ---


class TestPricingTable:
    def test_table_integrity(self) -> None:
        """[構造] PRICING_TABLE が文字列から ModelPricing への不変マッピングであることを検証します。"""
        from types import MappingProxyType

        assert isinstance(PRICING_TABLE, (dict, MappingProxyType))
        assert len(PRICING_TABLE) > 0

        for model_name, pricing in PRICING_TABLE.items():
            assert isinstance(model_name, str)
            assert isinstance(pricing, ModelPricing)

    @pytest.mark.parametrize(
        "model_key",
        [
            "gpt-6.3-astra",
            "gpt-6.2-astra",
            "gpt-6.2-sol",
            "gpt-6.1-terra",
            "gpt-6-astra",
            "gpt-6.1-sol",
            "gpt-6-luna",
            "gpt-5.6-terra",
            "gpt-5.6-sol",
            "gpt-5.6-luna",
            "gpt-5.4",
            "gpt-5.4-pro",
        ],
    )
    def test_essential_models_exist(self, model_key: str) -> None:
        """[コンテンツ] 仕様で定義された主要なモデルがテーブルに存在することを検証します。"""
        assert model_key in PRICING_TABLE

    @pytest.mark.parametrize(
        "model, expected_input, expected_output, expected_cached",
        [
            # GPT-6.3 / GPT-6.2 / GPT-6.1 / GPT-6 Series (Official)
            ("gpt-6.3-astra", 8.00, 40.00, 0.40),
            ("gpt-6.2-sol", 2.00, 10.00, 0.10),
            ("gpt-6.1-terra", 1.00, 5.00, 0.05),
            ("gpt-6-luna", 0.10, 0.50, 0.01),
            # Legacy / Compatibility Series
            ("gpt-6.2-astra", 8.00, 40.00, 0.40),
            ("gpt-6-astra", 10.00, 50.00, 1.00),
            ("gpt-6.1-sol", 2.00, 10.00, 0.10),
            ("gpt-5.6-sol", 5.00, 30.00, 0.50),
            ("gpt-5.6-terra", 2.00, 12.00, 0.20),
            ("gpt-5.6-luna", 0.20, 1.20, 0.02),
            ("gpt-5.4", 2.50, 15.00, 0.25),
            ("gpt-5.4-pro", 30.00, 180.00, 0.0),
        ],
    )
    def test_price_accuracy(
        self, model: str, expected_input: float, expected_output: float, expected_cached: float
    ) -> None:
        """[正確性] 価格設定が Pricing.txt と完全に一致していることを検証します。"""
        pricing = PRICING_TABLE[model]

        assert pricing.input_price == expected_input, f"{model} input price mismatch"
        assert pricing.output_price == expected_output, f"{model} output price mismatch"
        assert pricing.cached_input_price == expected_cached, f"{model} cached price mismatch"

    def test_pricing_sanity(self) -> None:
        """[健全性確認] マイナスの価格がないこと、また論理的な一貫性を確保します。"""
        for name, p in PRICING_TABLE.items():
            assert p.input_price >= 0, f"{name}: Negative input price"
            assert p.output_price >= 0, f"{name}: Negative output price"
            assert p.cached_input_price >= 0, f"{name}: Negative cached price"

            # General rule: Output is usually more expensive than Input
            # (Not strict for all future models, but true for current ones)
            if "pro" not in name:
                assert p.output_price >= p.input_price


class TestCostCalculator:
    def test_calculate_standard_and_cached_read_only(self) -> None:
        """通常入力 + キャッシュ読込 + 出力の基本コスト計算を検証します。"""
        # gpt-6.2-sol: input=2.0, cached=0.1, output=10.0
        usage = StreamUsage(input_tokens=10_000, cached_tokens=8_000, output_tokens=1_000)
        res = CostCalculator.calculate("gpt-6.2-sol", usage)
        # uncached = 2000 * 2.0/1M = 0.00400
        # cached = 8000 * 0.1/1M = 0.00080
        # output = 1000 * 10.0/1M = 0.01000 -> total = 0.01480
        assert res == "Cost: $0.01480 | In: 10000 (Cache: 8000) | Out: 1000"

    def test_calculate_with_30m_and_12h_cache_writes(self) -> None:
        """30m (1.25x) および 12h (2.5x) のキャッシュ書き込み課金と二重課金防止を検証します。"""
        # gpt-6.2-sol: input=2.0, cached=0.1, output=10.0
        # ordinary = 12000 - 4000 - (3000 + 4000) = 1000
        usage = StreamUsage(
            input_tokens=12_000,
            cached_tokens=4_000,
            cache_write_tokens=7_000,
            cache_write_30m_tokens=3_000,
            cache_write_12h_tokens=4_000,
            output_tokens=500,
        )
        res = CostCalculator.calculate("gpt-6.2-sol", usage)
        # ordinary: 1000 * 2.0 / 1M = 0.00200
        # cached:   4000 * 0.1 / 1M = 0.00040
        # 30m w:    3000 * (2.0 * 1.25) / 1M = 0.00750
        # 12h w:    4000 * (2.0 * 2.5) / 1M  = 0.02000
        # output:    500 * 10.0 / 1M = 0.00500
        # total = 0.03490
        assert res == "Cost: $0.03490 | In: 12000 (Cache: 4000, Write: 7000) | Out: 500"

    def test_calculate_cache_write_total_fallback_to_30m(self) -> None:
        """cache_write_tokens のみ指定された場合に 30m (1.25x) として計算されることを検証します。"""
        usage = StreamUsage(
            input_tokens=4_000,
            cached_tokens=0,
            cache_write_tokens=4_000,
            output_tokens=0,
        )
        res = CostCalculator.calculate("gpt-6.2-sol", usage)
        # 4000 * (2.0 * 1.25) / 1M = 0.01000
        assert res == "Cost: $0.01000 | In: 4000 (Cache: 0, Write: 4000) | Out: 0"

    def test_calculate_gpt_6_1_terra_standard_and_cached(self) -> None:
        """gpt-6.1-terra の通常入力 + キャッシュ読込 + 出力のコスト計算を検証します。"""
        # gpt-6.1-terra: input=1.0, cached=0.05, output=5.0
        usage = StreamUsage(input_tokens=10_000, cached_tokens=8_000, output_tokens=1_000)
        res = CostCalculator.calculate("gpt-6.1-terra", usage)
        # uncached = 2000 * 1.0/1M = 0.00200
        # cached = 8000 * 0.05/1M = 0.00040
        # output = 1000 * 5.0/1M = 0.00500 -> total = 0.00740
        assert res == "Cost: $0.00740 | In: 10000 (Cache: 8000) | Out: 1000"


class TestCalculateMaxOutputTokens:
    @pytest.mark.parametrize(
        ("model_name", "expected_tokens"),
        [
            # gpt-6.2-sol: 300/160 = $1.875 / $10/1M = 187,500 -> clamped to 128,000
            ("gpt-6.2-sol", 128_000),
            # gpt-6.3-astra: 1500/160 = $9.375 / $40/1M = 234,375 -> clamped to 128,000
            ("gpt-6.3-astra", 128_000),
            # gpt-6.1-terra: 300/160 = $1.875 / $5/1M = 375,000 -> clamped to 128,000
            ("gpt-6.1-terra", 128_000),
            # gpt-6-luna: 300/160 = $1.875 / $0.5/1M = 3,750,000 -> clamped to 128,000
            ("gpt-6-luna", 128_000),
            # gpt-5.4-pro: 300/160 = $1.875 / $180/1M = 10,416
            ("gpt-5.4-pro", 10_416),
            # unknown model -> MODEL_MAX_OUTPUT_TOKENS fallback
            ("unknown-model", 128_000),
        ],
    )
    def test_calculate_max_output_tokens_by_model(self, model_name: str, expected_tokens: int) -> None:
        """モデル別の予算上限（300円 / Astra 1,500円、1ドル160円）とモデル上限(128,000)を検証します。"""
        from src.core.pricing import calculate_max_output_tokens

        assert calculate_max_output_tokens(model_name) == expected_tokens

    def test_calculate_max_output_tokens_rejects_non_positive_rate(self) -> None:
        """jpy_per_usd が 0 以下の場合に ValueError となることを検証します。"""
        from src.core.pricing import calculate_max_output_tokens

        with pytest.raises(ValueError, match="jpy_per_usd must be positive"):
            calculate_max_output_tokens("gpt-6.2-sol", jpy_per_usd=0.0)

        with pytest.raises(ValueError, match="jpy_per_usd must be positive and finite"):
            calculate_max_output_tokens("gpt-6.3-astra", jpy_per_usd=-10.0)

        with pytest.raises(ValueError, match="jpy_per_usd must be positive and finite"):
            calculate_max_output_tokens("gpt-6.2-sol", jpy_per_usd=float("nan"))

        with pytest.raises(ValueError, match="jpy_per_usd must be positive and finite"):
            calculate_max_output_tokens("gpt-6.2-sol", jpy_per_usd=float("inf"))

    def test_calculate_max_output_tokens_min_clamp_is_16(self) -> None:
        """極端に小さい予算でも Responses API 最小値 16 にクランプされることを検証します。"""
        from src.core.pricing import calculate_max_output_tokens

        assert calculate_max_output_tokens("gpt-6.3-astra", jpy_per_usd=1_000_000_000.0) == 16


class TestLongContextPricing:
    @pytest.mark.parametrize(
        ("model_name", "expected_short", "expected_long"),
        [
            # gpt-6.3-astra: short (in=8, cached=0.4, out=40) / long (in=16, cached=0.8, out=60)
            # 272_000: 272000*8/1M + 1000*40/1M = 2.176 + 0.04 = 2.21600
            # 272_001: 272001*16/1M + 1000*60/1M = 4.352016 + 0.06 = 4.41202
            ("gpt-6.3-astra", "2.21600", "4.41202"),
            # gpt-6.2-sol: short (in=2, out=10) / long (in=4, out=15)
            # 272_000: 0.544 + 0.01 = 0.55400
            # 272_001: 1.088004 + 0.015 = 1.10300
            ("gpt-6.2-sol", "0.55400", "1.10300"),
            # gpt-6.1-terra: short (in=1, out=5) / long (in=2, out=7.5)
            # 272_000: 0.272 + 0.005 = 0.27700
            # 272_001: 0.544002 + 0.0075 = 0.55150
            ("gpt-6.1-terra", "0.27700", "0.55150"),
            # gpt-6-luna: short (in=0.1, out=0.5) / long (in=0.2, out=0.75)
            # 272_000: 0.0272 + 0.0005 = 0.02770
            # 272_001: 0.0544002 + 0.00075 = 0.05515
            ("gpt-6-luna", "0.02770", "0.05515"),
        ],
    )
    def test_long_context_threshold_boundary(self, model_name: str, expected_short: str, expected_long: str) -> None:
        """272,000 トークン境界で Short / Long Context 倍率が正しく切り替わることを検証します。"""
        short_usage = StreamUsage(input_tokens=272_000, output_tokens=1_000)
        long_usage = StreamUsage(input_tokens=272_001, output_tokens=1_000)
        assert f"${expected_short}" in CostCalculator.calculate(model_name, short_usage)
        assert f"${expected_long}" in CostCalculator.calculate(model_name, long_usage)

    def test_long_context_with_cached_and_cache_writes(self) -> None:
        """Long Context 超過時にキャッシュ読込 (2x) および 30m/12h 書込 (2x * 1.25 / 2x * 2.5) が適用されることを検証します。"""
        # gpt-6.2-sol long: in=4.0, cached=0.2, w30=5.0, w12h=10.0, out=15.0
        usage = StreamUsage(
            input_tokens=300_000,
            cached_tokens=100_000,
            cache_write_tokens=150_000,
            cache_write_30m_tokens=50_000,
            cache_write_12h_tokens=100_000,
            output_tokens=1_000,
        )
        # uncached: 50_000 * 4.0 / 1M = 0.20000
        # cached:   100_000 * 0.2 / 1M = 0.02000
        # w30m:     50_000 * 5.0 / 1M = 0.25000
        # w12h:     100_000 * 10.0 / 1M = 1.00000
        # out:      1_000 * 15.0 / 1M = 0.01500
        # total = 1.48500
        res = CostCalculator.calculate("gpt-6.2-sol", usage)
        assert res == "Cost: $1.48500 | In: 300000 (Cache: 100000, Write: 150000) | Out: 1000"
