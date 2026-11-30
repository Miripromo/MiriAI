# Miri AI research diagnostics

## What changed

The completed-candle Ichimoku analysis now stores these additional fields under `ichimoku.research_features` in each new contract call's immutable evidence:

- EMA 9 and EMA 21 values and their alignment
- RSI(14) and a neutral/overbought/oversold zone
- ATR(14) and ATR as a percentage of the latest close
- `use_for_live_signal: false`

## What did not change

- The live UP/DOWN/WAIT decision rules are unchanged.
- No additional entry signals are created.
- No feature is represented as a probability or confidence score.
- Existing predictions, contract calls, and settlement records are not rewritten.
- The application remains read-only and does not place trades.

## Why

A claimed 64% historical rate cannot safely be improved by adding indicators without a chronological, out-of-sample test. The additional values are captured with each new immutable forecast so future research can compare feature alignment with official Kalshi settlements without lookahead or retroactively changing a call.

## Validation

Run:

```bash
python -m unittest -v
```

The test suite validates the live decision path, the new diagnostic calculations, current contract discovery, official settlement verification, immutable call behavior, and Telegram alert safeguards. Passing software tests do not establish predictive accuracy or profitability.
