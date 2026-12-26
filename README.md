# Zippto Night Owl

Night delivery profitability and customer intelligence: should Zippto keep its 00:00-04:00 service?

## Results
| # | Question | Answer |
|---|---|---|
| 1 | Delivered orders after cleaning (16 weeks) | 316,981 |
| 2 | Net GMV by city since launch, ranked | 1. Bengaluru ₹32,123,772; 2. Mumbai ₹29,164,027; 3. Gurugram ₹17,017,373; 4. Hyderabad ₹16,815,853 |
| 3 | Night share of orders since launch (%) | 16.89 |
| 4 | AOV: night vs day | day: 575.30; night: 475.08 |
| 5 | On-time %: night vs day | day: 66.58; night: 80.31 |
| 6 | Contribution margin per order: night vs day | day: 97.17; night: -21.52 |
| 7 | City with most negative night CM per order | Hyderabad (₹-52.14) |
| 8 | Night repeat rate (%) | 85.72% (7,687 of 8,968) |
| 9 | Refund rate (% of GMV): night vs day | day: 1.81; night: 2.72 |
| 10 | Duplicate order rows removed | 3,702 |
| 11 | Raw rows with UTC timestamps | 102,224 |
| 12 | Night orders per assigned user and % lift | free 0.7467, control 0.6501, lift 14.85% |

Queries are in `sql/` and `reports/answers.md`; the decision is in `reports/cfo_memo.pdf`.

## Architecture
```mermaid
flowchart LR
  Z[Dataset ZIP] --> R[data/raw] --> C[Cleaning + audit log] --> D[(DuckDB)]
  C --> I[data/processed/intermediate]
  D --> A[Analytics, economics, A/B, customers, forecast]
  A --> S[Streamlit dashboard]
  A --> P[PDF reports]
  Q[Question] --> L[Predefined intent or LLM] --> V[SQL guard] --> D
```

## Features
Audited ETL, 12 questions in SQL and pandas, unit economics with break-even and scenarios, intention-to-treat
experiment analysis with novelty check, RFM and cohorts, 28-day forecast, ask-the-data assistant (works without
an LLM), 12-page dashboard, CSV exports, PDF memo and report.

## Run it (Python 3.12)
    python -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt
    python -m src.pipeline path/to/dataset.zip
    python -m src.reporting.report
    python -m pytest
    streamlit run app.py
Windows activation: `.venv\\Scripts\\activate`.

## Dataset
Orders (16 weeks from 3 Aug 2026), customers, stores, riders, experiment assignment and two cost files.
Raw data is never modified and is not committed.

## Methodology
- **Cleaning:** UTC to IST, city aliases, duplicate order IDs (exact and cross-system), test and non-delivered
  orders removed, refunds linked through the `-R` ID and attributed to the original order's time.
- **Margin:** 22% x (GMV - discount) + delivery fee - rider (by hour) - Rs 7 packaging - Rs 2,300 per
  night-enabled store per night.
- **Experiment:** all assigned users; two-proportion z and Welch tests, Holm correction, bootstrap intervals.
- **Forecast:** time-ordered; model picked on two earlier validation folds, then scored on the last 14 days.

## Limitations
- Only the fee waiver was randomised, so nothing here proves what night access does to retention.
- 8 weeks since launch; the 4-week forecast is indicative and its intervals are approximate.
- Scenarios hold behaviour elsewhere fixed and assume closed stores save the whole night cost.
- Margin excludes refunds; the after-refunds view is shown separately.
- Randomisation: group size, pre-launch orders and city mix balance; signup tenure differs by about 3 days (p<0.01).
- The LLM path is tested with a stand-in model, not a live Ollama or hosted service. Its number check
  cannot validate reasoning, so read the SQL.
- No screenshots are included yet; capture them from the running app.

See `docs/AI_JUDGMENT.md` and `docs/DEPLOYMENT.md`.
