"""Zero-dependency regression tests for V11.8.1 fixes in stock_analysis_v117.py."""

from __future__ import annotations

import ast
import sys
import unittest
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import stock_analysis_v117 as sa


class TestV1181Fixes(unittest.TestCase):
    def test_flat_zero_volume_series_is_strictly_neutral(self) -> None:
        flat_bars = [
            {"date": f"2026-12-{(i % 28) + 1:02d}", "open": 100.0, "high": 100.0, "low": 100.0, "close": 100.0, "volume": 0.0}
            for i in range(65)
        ]
        series = sa.compute_series(flat_bars)
        self.assertEqual(series["rsi"][-1], 50.0)
        self.assertEqual(series["mfi"][-1], 50.0)

        rows, tech_score = sa.evaluate_ten_indicators(series)
        self.assertEqual(len(rows), 10)
        self.assertEqual(tech_score, 0.0)
        for r in rows:
            self.assertEqual(r["方向"], "中性", f"Expected neutral for {r}")
            self.assertEqual(r["分數"], 0.0, f"Expected 0.0 for {r}")

    def test_zero_volume_rising_mfi_is_neutral_not_100(self) -> None:
        zv_bars = [
            {"date": f"2026-12-{(i % 28) + 1:02d}", "open": 100.0 + i, "high": 101.0 + i, "low": 99.0 + i, "close": 100.5 + i, "volume": 0.0}
            for i in range(30)
        ]
        series = sa.compute_series(zv_bars)
        self.assertEqual(series["mfi"][-1], 50.0)

    def test_is_date_stale_catches_past_invalid_and_future_dates(self) -> None:
        today = date(2026, 12, 13)
        self.assertEqual(sa.is_date_stale("2026-12-12", today=today), (False, 1))
        self.assertEqual(sa.is_date_stale("2026-12-08", today=today), (False, 5))
        self.assertEqual(sa.is_date_stale("2026-12-07", today=today), (True, 6))
        self.assertEqual(sa.is_date_stale("2026-12-18", today=today), (True, -5))
        self.assertEqual(sa.is_date_stale("not-a-date", today=today), (True, None))

    def test_rsi_color_and_all_18_flat_files_clean(self) -> None:
        src = (ROOT / "stock_analysis_v117.py").read_text(encoding="utf-8")
        # V11.8.2：RSI 改為兩種主題皆通過 dataviz 驗證的 #8B5CF6（亮青在白底對比不足）
        self.assertIn("#8B5CF6", src)
        self.assertNotIn('color="#06B6D4"', src)

        py_files = sorted(ROOT.glob("*.py"))
        # v11.10 adds market_screener_v1110.py for ETF dividend calendar, MA60 badges, and TWSE screener.
        self.assertEqual(len(py_files), 20)
        self.assertIn("live_visuals.py", {p.name for p in py_files})
        self.assertTrue({"chip_research.py", "chip_views.py", "market_live.py", "market_screener_v1110.py"} <= {p.name for p in py_files})
        for p in py_files:
            code = p.read_text(encoding="utf-8")
            ast.parse(code, filename=p.name)
            self.assertNotIn("shioaji", code.lower())
            self.assertNotIn("place_order", code)


if __name__ == "__main__":
    unittest.main()
