"""Read-only attribution of immutable Miri calls against official settlements.

This report is descriptive research, not a trained model, confidence estimate,
or recommendation to change live signal rules. Only finalized Kalshi outcomes
count toward accuracy.
"""
import json


def _pct(wins, verified):
    return round(100.0 * wins / verified, 1) if verified else None


def _summary(rows):
    verified = [r for r in rows if r.get("status") == "verified"
                and r.get("result") in ("UP", "DOWN")]
    wins = sum(r.get("direction") == r.get("result") for r in verified)
    return {
        "calls": len(rows),
        "verified": len(verified),
        "pending_or_unresolved": len(rows) - len(verified),
        "wins": wins,
        "losses": len(verified) - wins,
        "accuracy_pct": _pct(wins, len(verified)),
        "minimum_30_verified_for_interpretation": len(verified) >= 30,
    }


def _bucket(value, edges, labels):
    if not isinstance(value, (int, float)):
        return "unknown"
    for edge, label in zip(edges, labels):
        if value < edge:
            return label
    return labels[-1]


def build_report(records):
    """Build per-model, per-symbol and frozen-feature outcome breakdowns."""
    rows = []
    for source in records:
        row = dict(source)
        try:
            evidence = json.loads(row.get("evidence") or "{}")
            if not isinstance(evidence, dict):
                evidence = {}
        except (TypeError, ValueError):
            evidence = {}
        row["_evidence"] = evidence
        rows.append(row)

    models = sorted({str(r.get("model_version") or "unknown") for r in rows})
    report = {
        "kind": "descriptive_settlement_attribution",
        "not_a_probability_or_backtest": True,
        "accuracy_denominator": "verified official Kalshi settlements only",
        "models": {},
    }

    for model in models:
        model_rows = [r for r in rows
                      if str(r.get("model_version") or "unknown") == model]
        model_result = {"overall": _summary(model_rows), "symbols": {},
                        "feature_splits": {}}
        for symbol in ("BTC", "ETH"):
            model_result["symbols"][symbol] = _summary(
                [r for r in model_rows if r.get("symbol") == symbol])

        groups = {
            "momentum_alignment": {},
            "rsi7_zone": {},
            "atr14_pct_regime": {},
            "score_strength": {},
        }
        for row in model_rows:
            ev = row["_evidence"]
            momentum = ev.get("momentum") or {}
            ichimoku = ev.get("ichimoku") or {}
            features = ichimoku.get("research_features") or {}
            direction = row.get("direction")
            mom_direction = momentum.get("direction")
            alignment = ("agree" if mom_direction == direction else
                         "conflict" if mom_direction in ("UP", "DOWN") else
                         "neutral_or_wait")
            rsi = features.get("rsi7")
            rsi_zone = _bucket(rsi, [30, 45, 55, 70],
                               ["oversold", "weak", "neutral", "strong", "overbought"])
            atr = features.get("atr14_pct")
            atr_zone = _bucket(atr, [0.03, 0.08],
                               ["low", "normal", "high"])
            score = row.get("score")
            score_zone = _bucket(score, [20, 40, 60, 80],
                                 ["very_low", "low", "medium", "high", "very_high"])
            for name, key in (
                ("momentum_alignment", alignment),
                ("rsi7_zone", rsi_zone),
                ("atr14_pct_regime", atr_zone),
                ("score_strength", score_zone),
            ):
                groups[name].setdefault(key, []).append(row)

        for name, buckets in groups.items():
            model_result["feature_splits"][name] = {
                key: _summary(bucket_rows)
                for key, bucket_rows in sorted(buckets.items())
            }
        report["models"][model] = model_result

    return report
