# idscout

Tracks Swedish VW ID.4 / ID.5 listings (≤ 350k SEK), stores price history in SQLite and ranks
cars by discount against a year/mileage price fit.

```
pip install -e '.[dev]'
idscout scan      # fetch + store
idscout top -n 15 # best value (+ AI verdicts)
idscout analyze -n 10 # LLM analysis via Copilot CLI (Copilot CLI; needs `COPILOT_GITHUB_TOKEN` or `GITHUB_TOKEN` + `copilot-requests: write`)
pytest
```

Dashboard: `idscout export` writes `docs/candidates.json`; `docs/index.html` (GitHub Pages, source: main /docs) shows sortable table, comparison and AI summaries.

A GitHub Actions cron runs the scan twice daily and commits `data/idscout.db`.
The Blocket adapter is best-effort and must be verified against the live site.
Next: Wayke/Bytbil adapters, battery-size/trim features, LLM analysis via Copilot CLI.
