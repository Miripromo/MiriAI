"""Read-only attribution of immutable Miri calls against official settlements.

This report is descriptive research, not a trained model, confidence estimate,
or recommendation to change live signal rules. Only finalized Kalshi outcomes
count toward accuracy. All diagnostics are derived from evidence frozen when
each call was recorded; this module never recalculates or changes a live signal.
"""
import json


def _pct(wins, verified):
    return round(100.0 * wins / verified, 1) if verified else None


def _number(value):
    try:
        result = float(value)
        return result if result == result and abs(result) != float("inf") else None
    except (TypeError, ValueError):
        return None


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
    value = _number(value)
    if value is None:
        return "unknown"
    for edge, label in zip(edges, labels):
        if value < edge:
            return label
    return labels[-1]


def _evidence(row):
    try:
        value = json.loads(row.get("evidence") or "{}")
    except (TypeError, ValueError):
        return {}
    if not isinstance(value, dict):
        return {}

    # Evidence is persisted JSON, but legacy or damaged rows may contain the
    # wrong JSON type at nested keys. Normalize shapes for report availability.
    for key in ("market", "momentum", "ichimoku"):
        if not isinstance(value.get(key), dict):
            value[key] = {}
    ichimoku = value["ichimoku"]
    if not isinstance(ichimoku.get("research_features"), dict):
        ichimoku["research_features"] = {}
    if not isinstance(value.get("checks"), list):
        value["checks"] = []
    return value


def _settlement_evidence(row):
    """Audit saved Kalshi settlement evidence without making network requests."""
    try:
        evidence = json.loads(row.get("settlement_evidence") or "")
    except (TypeError, ValueError):
        return {}, "missing_or_malformed"
    if not isinstance(evidence, dict):
        return {}, "missing_or_malformed"
    if evidence.get("ticker") != row.get("ticker"):
        return evidence, "ticker_mismatch"
    if evidence.get("is_provisional"):
        return evidence, "provisional"
    if evidence.get("status") not in ("finalized", "settled"):
        return evidence, "not_finalized"
    expected = {"yes": "UP", "no": "DOWN"}.get(str(evidence.get("result") or "").lower())
    if expected is None or expected != row.get("result"):
        return evidence, "result_mismatch"
    return evidence, "verified_official"


def _settlement_chronology(rows):
    """Return verified call outcomes in official settlement time order.

    Rows with a `verified` database status are retained for reconciliation, but
    marked official only when their frozen Kalshi evidence matches ticker,
    final status, non-provisional flag, and result. Missing evidence is never
    silently treated as official.
    """
    chronology = []
    for row in rows:
        if row.get("status") != "verified" or row.get("result") not in ("UP", "DOWN"):
            continue
        evidence, audit_status = _settlement_evidence(row)
        settlement_ts = _number(evidence.get("settlement_ts"))
        verified_at = _number(row.get("verified_at"))
        chronology.append({
            "ticker": row.get("ticker"),
            "symbol": row.get("symbol"),
            "model_version": row.get("model_version"),
            "created": row.get("created"),
            "close_ts": row.get("close_ts"),
            "verified_at": row.get("verified_at"),
            "settlement_ts": int(settlement_ts) if settlement_ts is not None else None,
            "direction": row.get("direction"),
            "result": row.get("result"),
            "correct": row.get("direction") == row.get("result"),
            "official_evidence_status": audit_status,
            "official_evidence_verified": audit_status == "verified_official",
        })
    chronology.sort(key=lambda item: (
        _number(item.get("settlement_ts")) or _number(item.get("verified_at")) or 0,
        _number(item.get("close_ts")) or 0,
        _number(item.get("created")) or 0,
        str(item.get("ticker") or ""),
    ))
    return chronology


def _diagnostic(row):
    ev = _evidence(row)
    market = ev.get("market") or {}
    momentum = ev.get("momentum") or {}
    ichimoku = ev.get("ichimoku") or {}
    features = ichimoku.get("research_features") or {}
    direction = row.get("direction")
    mom_direction = momentum.get("direction")
    target = _number(market.get("target"))
    spot = _number(row.get("reference_price"))
    candle_close = _number(ichimoku.get("close"))
    distance = spot - target if spot is not None and target is not None else None
    checks = ev.get("checks") or []
    passed = sum(bool(item.get("passed")) for item in checks if isinstance(item, dict))
    failed = sum(not bool(item.get("passed")) for item in checks if isinstance(item, dict))
    created = _number(row.get("created"))
    close_ts = _number(row.get("close_ts"))
    remaining = max(0, int(close_ts - created)) if created is not None and close_ts is not None else None
    ema5 = _number(features.get("ema5"))
    ema13 = _number(features.get("ema13"))
    ema9 = _number(features.get("ema9"))
    ema21 = _number(features.get("ema21"))
    trend_fast = ema9 if ema9 is not None else ema5
    trend_slow = ema21 if ema21 is not None else ema13
    spread_pct = _number(features.get("ema_spread_pct"))
    if spread_pct is None and trend_fast is not None and trend_slow not in (None, 0):
        spread_pct = 100.0 * (trend_fast / trend_slow - 1.0)
    alignment = ("agree" if mom_direction == direction else
                 "conflict" if mom_direction in ("UP", "DOWN") else "neutral_or_wait")
    return {
        "ticker": row.get("ticker"),
        "symbol": row.get("symbol"),
        "created": row.get("created"),
        "close_ts": row.get("close_ts"),
        "direction": direction,
        "status": row.get("status"),
        "result": row.get("result"),
        "correct": (direction == row.get("result")) if row.get("status") == "verified" else None,
        "reference_spot": spot,
        "contract_target": target,
        "spot_minus_target": round(distance, 8) if distance is not None else None,
        "spot_target_distance_pct": round(100.0 * distance / target, 6)
            if distance is not None and target not in (None, 0) else None,
        "candle_close": candle_close,
        "candle_minus_target": round(candle_close - target, 8)
            if candle_close is not None and target is not None else None,
        "seconds_to_close_at_recording": remaining,
        "momentum_direction": mom_direction,
        "momentum_score": _number(row.get("score")),
        "momentum_alignment": alignment,
        "ichimoku_strength_pct": _number(ichimoku.get("strength")),
        "rsi7": _number(features.get("rsi7")),
        "rsi14": _number(features.get("rsi14")),
        "ema5": ema5,
        "ema13": ema13,
        "ema9": ema9,
        "ema21": ema21,
        "ema_spread_pct": spread_pct,
        "macd_histogram_pct": _number(features.get("macd_histogram_pct")),
        "atr14_pct": _number(features.get("atr14_pct")),
        "checks_passed": passed,
        "checks_failed": failed,
        "checks_total": passed + failed,
    }


def build_report(records):
    """Build per-model, per-symbol, frozen-feature, and settlement diagnostics."""
    rows = []
    for source in records:
        row = dict(source)
        row["_evidence"] = _evidence(row)
        rows.append(row)

    models = sorted({str(r.get("model_version") or "unknown") for r in rows})
    report = {
        "kind": "descriptive_settlement_attribution",
        "not_a_probability_or_backtest": True,
        "accuracy_denominator": "verified official Kalshi settlements only",
        "diagnostics_source": "frozen evidence captured when each call was recorded",
        "settlement_chronology_source": "saved Kalshi settlement_evidence; no live lookup",
        "minimum_verified_for_interpretation": 30,
        "models": {},
    }

    for model in models:
        model_rows = [r for r in rows
                      if str(r.get("model_version") or "unknown") == model]
        model_result = {"overall": _summary(model_rows), "symbols": {},
                        "feature_splits": {}, "trade_diagnostics": [],
                        "settlement_chronology": _settlement_chronology(model_rows)}
        for symbol in ("BTC", "ETH"):
            symbol_rows = [r for r in model_rows if r.get("symbol") == symbol]
            model_result["symbols"][symbol] = _summary(symbol_rows)
            model_result["symbols"][symbol]["official_evidence_verified"] = sum(
                item["official_evidence_verified"]
                for item in model_result["settlement_chronology"] if item["symbol"] == symbol)

        groups = {
            "momentum_alignment": {},
            "rsi7_zone": {},
            "rsi14_zone": {},
            "atr14_pct_regime": {},
            "ichimoku_strength": {},
            "ichimoku_direction": {},
            "momentum_strength": {},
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
            rsi7_zone = _bucket(features.get("rsi7"), [30, 45, 55, 70],
                                ["oversold", "weak", "neutral", "strong", "overbought"])
            rsi14_zone = _bucket(features.get("rsi14"), [30, 45, 55, 70],
                                 ["oversold", "weak", "neutral", "strong", "overbought"])
            atr_zone = _bucket(features.get("atr14_pct"), [0.03, 0.08],
                               ["low", "normal", "high"])
            # Model confluence strength and momentum score are separate metrics.
            ichimoku_zone = _bucket(ichimoku.get("strength"), [20, 40, 60, 80],
                                    ["very_low", "low", "medium", "high", "very_high"])
            momentum_zone = _bucket(row.get("score"), [20, 40, 60, 80],
                                    ["very_low", "low", "medium", "high", "very_high"])
            for name, key in (
                ("momentum_alignment", alignment),
                ("atr14_pct_regime", atr_zone),
                ("ichimoku_direction", ichimoku.get("direction", "unknown")),
                ("momentum_strength", momentum_zone),
            ):
                groups[name].setdefault(key, []).append(row)
            if features.get("rsi7") is not None or not features:
                groups["rsi7_zone"].setdefault(rsi7_zone, []).append(row)
            if features.get("rsi14") is not None:
                groups["rsi14_zone"].setdefault(rsi14_zone, []).append(row)
            if ichimoku.get("strength") is not None:
                groups["ichimoku_strength"].setdefault(ichimoku_zone, []).append(row)

        for name, buckets in groups.items():
            model_result["feature_splits"][name] = {
                key: _summary(bucket_rows)
                for key, bucket_rows in sorted(buckets.items())
            }
        diagnostics = [_diagnostic(row) for row in model_rows]
        diagnostics.sort(key=lambda item: _number(item.get("created")) or 0, reverse=True)
        model_result["trade_diagnostics"] = diagnostics
        model_result["diagnostic_coverage"] = {
            "calls_with_target": sum(d["contract_target"] is not None for d in diagnostics),
            "calls_with_rsi7": sum(d["rsi7"] is not None for d in diagnostics),
            "calls_with_rsi14": sum(d["rsi14"] is not None for d in diagnostics),
            "calls_with_ema_alignment": sum(
                (d["ema9"] is not None and d["ema21"] is not None)
                or (d["ema5"] is not None and d["ema13"] is not None)
                for d in diagnostics),
            "calls_with_remaining_time": sum(d["seconds_to_close_at_recording"] is not None for d in diagnostics),
            "calls_with_recorded_checks": sum(d["checks_total"] > 0 for d in diagnostics),
        }
        report["models"][model] = model_result

    return report
