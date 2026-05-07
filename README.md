# job_search — IT Job Discovery Tool

Scrapes Polish IT job boards, scores offers against your criteria, and outputs ranked CSVs.

**Sources:** JustJoin.it · NoFluffJobs · CzyJestEldorado.pl

---

## Setup

```bash
# 1. Create virtualenv and install deps
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
playwright install chromium

# 2. Run from the parent directory (one level above job_search/)
cd ..
python -m job_search.discovery.run
```

Outputs are written to:

- `job_search/matched_offers.csv` — all offers scoring ≥ 40
- `job_search/top_matches.csv` — top offers scoring ≥ 80

---

## Customising for yourself

All scoring knobs live in **`job_search/discovery/config.py`**:

| Config key               | What it controls                                             |
| ------------------------ | ------------------------------------------------------------ |
| `TECH_POSITIVE`          | Technologies and their point values                          |
| `TITLE_POSITIVE`         | Job title phrases and their point values                     |
| `REJECT_SIGNALS`         | Keywords that add rejection flags                            |
| `TITLE_REJECT_FRAGMENTS` | Title fragments that hard-reject (e.g. "frontend developer") |
| `PHP_CMS_SIGNALS`        | CMS tech that triggers PHP-CMS hard-reject                   |
| `PHP_QUALITY_SIGNALS`    | PHP frameworks that save an offer from CMS-reject            |
| `LOCATION_SCORES`        | Points for remote / hybrid / office                          |
| `HOME_CITY`              | Your city for hybrid/office scoring (default: `"poznań"`)    |
| `SALARY_*`               | Salary thresholds and their point values                     |
| `SENIORITY_SCORES`       | Points per seniority level                                   |
| `SCORE_BAND_A/B/C`       | Lane classification thresholds                               |

### Changing search queries

Each adapter has its own URL list at the top of the file:

- `discovery/adapters/justjoin.py` → `JUSTJOIN_URLS`
- `discovery/adapters/nofluffjobs.py` → `NFJ_URLS`
- `discovery/adapters/eldorado.py` → `ELDORADO_SEARCHES`

---

## Running tests

```bash
# From the parent directory
python -m pytest job_search/tests/ -v
```

---

## Project structure

```
job_search/
├── discovery/
│   ├── adapters/
│   │   ├── base.py          # BaseAdapter ABC
│   │   ├── _salary.py       # Salary string parser
│   │   ├── justjoin.py      # JustJoin.it (RSC parser)
│   │   ├── nofluffjobs.py   # NoFluffJobs (Playwright)
│   │   └── eldorado.py      # CzyJestEldorado (Playwright)
│   ├── config.py            # All scoring configuration
│   ├── schema.py            # JobOffer dataclass
│   ├── exporter.py          # CSV export
│   ├── history.py           # Seen-offer deduplication
│   ├── logger.py            # Logging setup
│   └── run.py               # Main orchestrator
├── scoring/
│   └── engine.py            # Scoring + rejection logic
├── tests/
│   ├── test_justjoin_rsc.py
│   ├── test_scoring.py
│   ├── test_schema.py
│   └── test_history.py
└── requirements.txt
```
