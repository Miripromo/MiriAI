import json
import unittest

import research_report


def call(symbol="BTC", direction="UP", result="UP", status="verified",
         model="miri-v3", momentum="UP", rsi=58, atr=0.05, score=65,
         strength=75):
    evidence = {
        "market": {"target": 100.0},
        "momentum": {"direction": momentum},
        "ichimoku": {
            "strength": strength,
            "close": 101.5,
            "research_features": {
                "rsi7": rsi, "atr14_pct": atr,
                "ema5": 102.0, "ema13": 101.0,
                "ema_spread_pct": 0.9901,
                "macd_histogram_pct": 0.002,
            },
        },
        "checks": [{"label": "target", "passed": True},
                   {"label": "quote", "passed": False}],
    }
    return {
        "ticker": f"KX{symbol}15M-TEST", "symbol": symbol, "direction": direction,
        "result": result, "status": status, "model_version": model,
        "score": score, "created": 1000, "close_ts": 1900,
        "verified_at": 2000, "reference_price": 101.0,
        "evidence": json.dumps(evidence),
    }


def settlement(row, *, result="yes", settlement_ts=1950, status="finalized",
               ticker=None, provisional=False):
    row["settlement_evidence"] = json.dumps({
        "ticker": ticker if ticker is not None else row["ticker"],
        "status": status, "result": result,
        "is_provisional": provisional, "settlement_ts": settlement_ts,
        "settlement_value_dollars": "101.00",
    })
    return row


class ResearchReportTests(unittest.TestCase):
    def test_only_official_verified_outcomes_count_toward_accuracy(self):
        report = research_report.build_report([
            call(), call(direction="DOWN", result="UP"),
            call(status="pending", result=None),
            call(status="unresolved", result=None),
        ])
        overall = report["models"]["miri-v3"]["overall"]
        self.assertEqual(overall["calls"], 4)
        self.assertEqual(overall["verified"], 2)
        self.assertEqual(overall["wins"], 1)
        self.assertEqual(overall["losses"], 1)
        self.assertEqual(overall["accuracy_pct"], 50.0)
        self.assertFalse(overall["minimum_30_verified_for_interpretation"])

    def test_breaks_down_by_asset_and_frozen_features(self):
        report = research_report.build_report([
            call(symbol="BTC", momentum="UP", rsi=58, atr=0.05),
            call(symbol="ETH", momentum="DOWN", rsi=25, atr=0.1,
                 direction="UP", result="DOWN"),
        ])
        model = report["models"]["miri-v3"]
        self.assertEqual(model["symbols"]["BTC"]["verified"], 1)
        self.assertEqual(model["symbols"]["ETH"]["losses"], 1)
        self.assertEqual(model["feature_splits"]["momentum_alignment"]["agree"]["wins"], 1)
        self.assertEqual(model["feature_splits"]["momentum_alignment"]["conflict"]["losses"], 1)
        self.assertEqual(model["feature_splits"]["rsi7_zone"]["oversold"]["verified"], 1)
        self.assertEqual(model["feature_splits"]["atr14_pct_regime"]["high"]["verified"], 1)

    def test_momentum_and_ichimoku_strength_are_separate_metrics(self):
        report = research_report.build_report([call(score=15, strength=85)])
        splits = report["models"]["miri-v3"]["feature_splits"]
        self.assertEqual(splits["momentum_strength"]["very_low"]["verified"], 1)
        self.assertEqual(splits["ichimoku_strength"]["very_high"]["verified"], 1)
        self.assertNotIn("score_strength", splits)

    def test_per_trade_diagnostics_use_frozen_evidence(self):
        report = research_report.build_report([call(score=15, strength=85)])
        model = report["models"]["miri-v3"]
        diagnostic = model["trade_diagnostics"][0]
        self.assertEqual(diagnostic["contract_target"], 100.0)
        self.assertEqual(diagnostic["spot_minus_target"], 1.0)
        self.assertEqual(diagnostic["seconds_to_close_at_recording"], 900)
        self.assertEqual(diagnostic["rsi7"], 58)
        self.assertEqual(diagnostic["momentum_score"], 15)
        self.assertEqual(diagnostic["ichimoku_strength_pct"], 85)
        self.assertEqual(diagnostic["checks_passed"], 1)
        self.assertEqual(diagnostic["checks_failed"], 1)
        self.assertEqual(model["diagnostic_coverage"]["calls_with_target"], 1)

    def test_malformed_evidence_is_safe_and_does_not_break_totals(self):
        row = call()
        row["evidence"] = "{bad json"
        report = research_report.build_report([row])
        model = report["models"]["miri-v3"]
        self.assertEqual(model["overall"]["verified"], 1)
        self.assertIn("unknown", model["feature_splits"]["rsi7_zone"])
        self.assertIsNone(model["trade_diagnostics"][0]["contract_target"])

    def test_wrong_nested_evidence_types_are_ignored_without_losing_settlements(self):
        row = call()
        row["evidence"] = json.dumps({
            "market": ["not", "a", "mapping"],
            "momentum": "not a mapping",
            "ichimoku": {"research_features": [1, 2, 3]},
            "checks": {"passed": True},
        })
        report = research_report.build_report([row])
        model = report["models"]["miri-v3"]
        self.assertEqual(model["overall"]["verified"], 1)
        diagnostic = model["trade_diagnostics"][0]
        self.assertIsNone(diagnostic["contract_target"])
        self.assertIsNone(diagnostic["momentum_direction"])
        self.assertEqual(diagnostic["checks_total"], 0)
        self.assertEqual(model["diagnostic_coverage"]["calls_with_recorded_checks"], 0)
        self.assertIn("unknown", model["feature_splits"]["rsi7_zone"])

    def test_settlement_chronology_uses_official_time_and_excludes_unverified_rows(self):
        older = settlement(call(), settlement_ts=1800)
        newer = settlement(call(symbol="ETH", direction="DOWN", result="DOWN"),
                           result="no", settlement_ts=1900)
        pending = call(status="pending", result=None)
        report = research_report.build_report([newer, pending, older])
        model = report["models"]["miri-v3"]
        chronology = model["settlement_chronology"]
        self.assertEqual([row["ticker"] for row in chronology],
                         ["KXBTC15M-TEST", "KXETH15M-TEST"])
        self.assertEqual([row["settlement_ts"] for row in chronology], [1800, 1900])
        self.assertTrue(all(row["official_evidence_verified"] for row in chronology))
        self.assertEqual(model["overall"]["verified"], 2)
        self.assertEqual(model["symbols"]["BTC"]["official_evidence_verified"], 1)
        self.assertEqual(model["symbols"]["ETH"]["official_evidence_verified"], 1)

    def test_missing_or_inconsistent_official_settlement_evidence_is_flagged(self):
        missing = call()
        mismatch = settlement(call(symbol="ETH"), result="no", ticker="OTHER")
        provisional = settlement(call(), provisional=True)
        report = research_report.build_report([missing, mismatch, provisional])
        chronology = report["models"]["miri-v3"]["settlement_chronology"]
        btc_statuses = [row["official_evidence_status"] for row in chronology
                        if row["symbol"] == "BTC"]
        eth_statuses = [row["official_evidence_status"] for row in chronology
                        if row["symbol"] == "ETH"]
        self.assertCountEqual(btc_statuses, ["provisional", "missing_or_malformed"])
        self.assertEqual(eth_statuses, ["ticker_mismatch"])
        self.assertFalse(any(row["official_evidence_verified"] for row in chronology))
        self.assertEqual(len(chronology), 3)

    def test_settlement_audit_checks_final_status_result_ticker_and_provisional_flag(self):
        rows = [
            settlement(call(), status="open"),
            settlement(call(), result="no"),
            settlement(call(), ticker="WRONG"),
            settlement(call(), provisional=True),
        ]
        report = research_report.build_report(rows)
        chronology = report["models"]["miri-v3"]["settlement_chronology"]
        self.assertEqual({row["official_evidence_status"] for row in chronology},
                         {"not_finalized", "result_mismatch", "ticker_mismatch", "provisional"})
        self.assertFalse(any(row["official_evidence_verified"] for row in chronology))


if __name__ == "__main__":
    unittest.main()
