import json
import unittest

import research_report


def call(symbol="BTC", direction="UP", result="UP", status="verified",
         model="miri-v3", momentum="UP", rsi=58, atr=0.05, score=65):
    evidence = {
        "momentum": {"direction": momentum},
        "ichimoku": {"research_features": {
            "rsi7": rsi, "atr14_pct": atr,
        }},
    }
    return {
        "symbol": symbol, "direction": direction, "result": result,
        "status": status, "model_version": model, "score": score,
        "evidence": json.dumps(evidence),
    }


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

    def test_malformed_evidence_is_safe_and_does_not_break_totals(self):
        row = call()
        row["evidence"] = "{bad json"
        report = research_report.build_report([row])
        self.assertEqual(report["models"]["miri-v3"]["overall"]["verified"], 1)
        self.assertIn("unknown", report["models"]["miri-v3"]["feature_splits"]["rsi7_zone"])


if __name__ == "__main__":
    unittest.main()
