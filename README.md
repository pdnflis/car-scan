# idscout

Tracks Swedish VW ID.4 / ID.5 listings (≤ 400k SEK), stores price history in SQLite and ranks
cars by discount against a year/mileage price fit. Candidates must have at most 8 000 mil and
an explicitly listed tow bar (dragkrok).

```
pip install -e '.[dev]'
idscout scan      # fetch Blocket, Riddermark and Wayke + store
idscout top -n 15 # best value (+ AI verdicts)
idscout analyze -n 10 # LLM analysis via Copilot CLI (Copilot CLI; needs `COPILOT_GITHUB_TOKEN` or `GITHUB_TOKEN` + `copilot-requests: write`)
pytest
```

Dashboard: `idscout export` writes `docs/candidates.json`; `docs/index.html` (GitHub Pages, source: main /docs) shows sortable table, comparison and AI summaries.
The dashboard also shows each listing's location and approximate straight-line distance from Malmö.
Coordinates are geocoded and cached in SQLite; missing locations are shown as unknown. Distance is
presentation-only and does not affect candidate eligibility, market value, or ranking.

A GitHub Actions cron runs the scan twice daily and commits `data/idscout.db`.
The Blocket and Wayke adapters are best-effort and must be verified against the live sites.
Wayke, Blocket and Riddermark listings are scanned; only candidates meeting the mileage and
tow-bar requirements are retained in the database. Mileage is displayed as Swedish mil in the
dashboard (1 mil = 10 km).
Next: Battery-size/trim features, LLM analysis via Copilot CLI.
