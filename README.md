# ufc-data-pipeline

[![ci](https://github.com/peter-chung/ufc-data-pipeline/actions/workflows/ci.yml/badge.svg)](https://github.com/peter-chung/ufc-data-pipeline/actions/workflows/ci.yml)
[![pipeline](https://github.com/peter-chung/ufc-data-pipeline/actions/workflows/pipeline.yml/badge.svg)](https://github.com/peter-chung/ufc-data-pipeline/actions/workflows/pipeline.yml)

The data engineering and machine learning behind **[FyteCenter](https://fyte-center.vercel.app)**, a UFC stats and predictions site. Every night this pipeline:
1. scrapes [UFC Stats](http://ufcstats.com)
2. loads it into BigQuery
3. models and tests it with dbt
4. retrains a fight-outcome model and scores upcoming fights
5. hands everything to the site's database

- **Scale:** every UFC fight since 1994. That's 9,000+ fights, 4,600+ fighters and 42,000+ per-round stat lines.
- **Data quality:** 63 dbt checks run nightly, plus a freshness check on the scraper.
- **Model:** 63.5% accuracy on 1,538 fights it never saw, against 54.8% for always picking the red corner.
- **Monitoring:** run history and data freshness are public on the site's [pipeline status page](https://fyte-center.vercel.app/status).

## How it fits together

FyteCenter is three repositories:

```mermaid
flowchart LR
    cron["cron-job.org<br/>(daily trigger)"] -->|workflow_dispatch| gha

    subgraph gha["ufc-data-pipeline · GitHub Actions"]
        direction TB
        scrape["Playwright scraper<br/>ufcstats.com"] --> raw[("BigQuery<br/>raw")]
        raw --> dbt["dbt build<br/>staging → marts<br/>63 tests + freshness"]
        dbt --> marts[("BigQuery<br/>analytics")]
        marts --> ml["ML: retrain + score<br/>upcoming fights"]
        ml --> marts
    end

    gha -->|"POST /sync<br/>(dbt results)"| sync["mma-scrape<br/>Node sync · Vercel"]
    marts --> sync
    espn["ESPN<br/>card times"] --> sync
    sync --> pg[("Supabase Postgres<br/>fightcenter schema")]
    pg --> site["fyte-center<br/>React · Vercel"]
```

| Repo | Role |
|---|---|
| **ufc-data-pipeline** (this one) | Scraping, the BigQuery warehouse, dbt models and tests, the prediction model, and orchestration |
| [mma-scrape](https://github.com/peter-chung/mma-scrape) | Syncs the warehouse into Postgres in one transaction, adds ESPN broadcast times, and records each run |
| [fyte-center](https://github.com/peter-chung/fyte-center) | The site: event cards, fight and fighter pages, the model's record, insights and pipeline status |

## Data model

Raw scrapes are appended to BigQuery as nested JSON: each event holds its fights, and each fight holds both fighters' totals and round-by-round stats. dbt turns them into tested tables:

| Layer | Model | Grain |
|---|---|---|
| staging | `stg_events` | One row per event, with `event_status` (`completed`, `upcoming`, `cancelled`) |
| staging | `stg_events__fights` | One row per fight: method, timing, both fighters' fight totals |
| staging | `stg_events__fight_rounds` | One row per fighter per round |
| staging | `stg_fighter_profiles`, `stg_fighter_profiles__fight_history` | Latest profile per fighter; their listed fight history |
| marts | `fct_fights` | One row per fight, enriched with event and fighter details |
| marts | `fct_fight_rounds` | Per-round stats with event date and status for filtering |
| marts | `dim_fighters` | One row per fighter: physicals, career rates, UFC record |
| ml | `ml_fighter_fights`, `ml_fighter_prefight`, `ml_fight_features` | Each fighter's state *going into* each fight (no lookahead) |
| marts/insights | `insight_*` (4 models) | Small aggregates behind the site's [insights page](https://fyte-center.vercel.app/insights) |
| marts/tableau | `tableau_fights`, `tableau_fighter_fights` | Flat, labelled tables for the Tableau Public dashboard (see below) |

**Incremental scraping.** Completed events already in the warehouse are skipped; only new and upcoming events are scraped. Fighter profiles are re-scraped only when a fighter's record has changed, or when they just fought. A nightly run takes about 4 minutes.

## Data quality

- **dbt tests (63):**
  - **Keys:** unique, not-null keys on every model.
  - **Values:** accepted values for statuses, corners and methods.
  - **Relationships:** fights → events → fighters.
  - **Plausibility:** a singular test fails if any insight percentage is out of range or rests on too few fights.
- **Source freshness:** the scraper's nightly snapshot warns after 36 hours without a load and errors after 72.
- **Validated against the source:** the per-round model's rounds add up exactly to `fct_fights`' totals for all 17,984 fighter-fights (strikes, head strikes, knockdowns, control time).
- **CI on every pull request:**
  - `pytest`: parsers, Elo, the no-lookahead feature check, model symmetry and the run summary.
  - `dbt parse`: catches broken refs and YAML before they reach the nightly run.
- **Reporting:** each run sends its results (models built, tests passed or failed, freshness, last scrape time) to the sync, which records them for the public [status page](https://fyte-center.vercel.app/status).

## The prediction model

Logistic regression on red-minus-blue feature differences (`ml/model.py`, `ml/features.py`). It trains on fights from 2001 on: earlier UFC Stats pages have few per-fight stats, and the sport looked little like today's, with no weight classes and with tournaments. The model's features:
- **Ratings:** Elo, updated fight by fight.
- **Recent form:** recency-weighted strike and grappling rates, where each earlier fight counts half as much as one two fights later.
- **Record:** career and pro record.
- **Physicals:** reach, height and age.
- **Context:** layoff length, and debut flags.

**Corner-neutral by design.** The model trains on every fight from both corners' points of view, with no intercept, and averages both views when it scores a fight. So swapping the corners gives exactly `1 − p`, and a unit test enforces it. The red corner won 64% of fights from 2001–2023 but only 55% since; leaving corner position out predicted recent fights better.

**Honest evaluation.** Each night the model is trained only on fights before a rolling cutoff (January 1, two years before the latest fight; currently 2024) and scored on every fight since. It's then retrained on all fights to score upcoming bouts. The numbers below are from the latest run:

| Backtest (Jan 2024 to Nov 2026) | |
|---|---|
| Fights | 1,538 |
| Accuracy | **63.5%** (65.1% when both fighters have 3+ UFC fights) |
| Baseline: always pick the red corner | 54.8% |
| Log loss / Brier score | 0.638 / 0.224 |

The site's [model record](https://fyte-center.vercel.app/model) page shows its calibration: how often a favourite actually wins at each confidence level. The model comes out slightly underconfident.

## Orchestration and infrastructure

- **Trigger:** [cron-job.org](https://cron-job.org) starts the workflow through GitHub's `workflow_dispatch` API every day. A `schedule:` trigger would run late and gets disabled after 60 days without commits.
- **Keyless GCP auth:** Workload Identity Federation maps this repository's master branch to a service account. That account can only write to the `raw` and `analytics` datasets. No JSON keys are stored anywhere.
- **Failure handling:**
  - A failed prediction step doesn't hold back the night's data: the sync still runs, then the job fails so it isn't missed.
  - A backup sync runs each morning.
  - Every run, failed or not, is recorded on the status page.
- **Concurrency:** runs never overlap (`concurrency: pipeline`).

## Tableau feed

Tableau Public can't connect to BigQuery, but it can read a Google Sheet and refresh from it daily. So after each nightly sync, `tableau/update_sheet.py` writes the two `tableau_*` models to a Google Sheet, one tab each:
- **`Fights`:** one row per fight since 2001, with event, location (with city coordinates from the `venue_city_coords` seed), method, timing, both corners' stats and the model's prediction.
- **`Fighter Fights`:** one row per fighter per fight, for per-fighter analysis.

The Sheet feeds **[UFC Explorer](https://public.tableau.com/app/profile/peter.chung3936/viz/UFCExplorer/UFCExplorer)** on Tableau Public. It maps where the UFC fights, tracks how fights end by year, compares weight classes and plots fighter styles, with shared filters and click-to-filter across every view.

**How it's written**
- **Headers:** plain English ("Event Date").
- **Dates:** real Sheets dates, so Tableau types them correctly.
- **Grid:** each tab is resized to fit exactly.
- **Non-blocking:** the step never fails the nightly run.

**Setup:**
1. Share the Sheet, as Editor, with the pipeline's service account.
2. Enable the Google Sheets API on the project.
3. Store the Sheet's ID as the `TABLEAU_SHEET_ID` repository secret. Without it, the step skips.

`python -m tableau.update_sheet --dry-run` prints row counts and a sample without writing.

## Repository layout

```
scrapers/ufcstats/   Playwright + BeautifulSoup scrapers for events, fights and fighter profiles
warehouse/           BigQuery schemas, loaders and readers
dbt/                 staging, marts, ml and insights models; tests; CI profile
ml/                  features, the model, nightly predictions and backtest
tests/               pytest suite
run_pipeline.py      scrape and load (the workflow's first step)
dbt_run_summary.py   summarises each dbt run for the status page
tableau/             writes the Tableau tables to the dashboard's Google Sheet
```

## Running it locally

Requires Python 3.12 and a Google Cloud project with BigQuery.

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
python -m playwright install chromium
gcloud auth application-default login                 # BigQuery credentials

pytest                                                # unit tests, no cloud needed
python run_pipeline.py                                # scrape UFC Stats and load raw
cd dbt && dbt build && cd ..                          # models + tests (uses ~/.dbt/profiles.yml)
python -m ml.predict --dry-run                        # backtest and predictions, writes nothing
```

The dbt profile for CI lives in `dbt/ci/profiles.yml`. It has no secrets; it uses whatever Application Default Credentials are present.
