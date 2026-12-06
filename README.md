# idscout

Tracks Swedish VW ID.4 / ID.5 listings, stores price history in SQLite and ranks unique cars by
relative value. Defaults are at most 400 000 SEK, 8 000 mil and an explicitly listed tow bar.
Duplicate copies across Blocket, Riddermark and Wayke are merged into one car.

```sh
pip install -e '.[dev]'
cp .idscout.toml.example .idscout.toml  # optional
idscout scan
idscout top -n 15
idscout analyze -n 10                   # or: --all
idscout watch wayke/<id> saved --note "Call dealer"
idscout export
pytest
```

`idscout --config path/to/config.toml scan` loads persistent defaults. Configuration can also use
`IDSCOUT_MAX_PRICE`, `IDSCOUT_ANALYSIS_COUNT`, `IDSCOUT_HOME_NAME`, home coordinates and
`IDSCOUT_GEOCODE_MAX_REQUESTS`. The AI command requires Copilot CLI and `COPILOT_GITHUB_TOKEN` or
`GITHUB_TOKEN` with `copilot-requests: write`.

## Dashboard

`idscout export` writes `docs/candidates.json`; `docs/index.html` is designed for GitHub Pages.
The dashboard supports:

- model, trim, battery, year, drivetrain, heat-pump, source, status, price and AI filters;
- saved/contacted/test-drive/rejected states persisted in browser storage;
- comparing up to ten cars and opening every source copy of a merged listing;
- source health, days listed, price-change percentage/history and structured vehicle attributes;
- approximate straight-line distance from the configured home location without affecting Value;
- mobile horizontal tables and compact controls.

**Value** is the percentage below an internal duplicate-aware regression fitted from active listings.
It uses year, mileage, ID model, trim, battery and drivetrain when enough data is available, with a
simpler year/mileage fallback for small samples. It is not an external appraisal. The estimate includes
all currently active market evidence and its sample size is shown in listing details.

## Automation and notifications

A GitHub Actions cron scans twice daily with retries. AI failures do not prevent data publication.
Set the optional `IDSCOUT_WEBHOOK_URL` secret locally or in the workflow to receive a generic JSON
webhook for new listings and price drops. `idscout export --notify` sends at most the first 50 event
messages in a payload while keeping export successful if the webhook fails.

Live source/geocoding smoke tests are opt-in because they contact third-party services:

```sh
IDSCOUT_LIVE_TESTS=1 pytest -m integration
```

The SQLite schema is versioned in `schema_meta`; supported additive upgrades run automatically.
Blocket and Wayke remain best-effort HTML adapters and source-health warnings identify failures or
stale snapshots.
