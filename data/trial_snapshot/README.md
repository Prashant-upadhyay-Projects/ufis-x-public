# Trial Snapshot — August 5, 2024 Yen Carry Unwind

This folder contains a single JSON file (`snapshot.json`) with
approximate published market levels from August 5, 2024 — the day the
Nikkei fell 12.4% and the global yen carry trade unwound in roughly six
trading hours.

## Why this snapshot exists

`demo/trial_run_structured.py` defaults to fetching live data from FRED
and Yahoo Finance. When the FRED API key is missing, the network is
unreachable, or the user just wants to verify the pipeline produces
sensible output before wiring up credentials, the script falls back to
this snapshot.

The August 5, 2024 levels were chosen because:

- They represent a recent, well-documented stress event.
- All four `carry_stress_components` (yen / jp_yield / vix / rate_diff)
  are extreme enough that every IFL output should clearly fire.
- Anyone familiar with that day can sanity-check the values against
  their own memory.

## Provenance

Values are **approximate published market levels** as reported by
Reuters, FT, Bloomberg, and the Bank of Japan on August 5, 2024. They
should not be treated as official tick data. Replace with a live FRED +
yfinance fetch for any actual analysis.

The consensus / rolling_std values are constructed to be consistent with
typical 12-month trailing distributions of the relevant series; they
are not survey-consensus values.

## Replacing this snapshot

To run Trial #1 against a different historical date, replace
`snapshot.json` with the same schema populated from any credible source
(your Bloomberg terminal, FRED at a fixed `observation_end`, Yahoo
Finance historicals). The structure is:

```json
{
  "as_of": "YYYY-MM-DD",
  "label": "human-readable label",
  "macro_state": { ... },
  "releases":   [ { name, actual, consensus, rolling_std, is_policy, revision }, ... ],
  "yields":     [ { tenor, observed, expected, rolling_std }, ... ]
}
```
