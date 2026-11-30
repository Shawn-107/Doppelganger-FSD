# Spending Doppelgänger

An AI twin of your spending: it learns your money habits from transactions, predicts where the month will
end, flags unusual spends, and recommends what to cut. Built for the "Digital Doppelgänger" brief.

**Learn → Understand → Predict → Recommend → Adapt**

| Stage | What the system does |
|---|---|
| Learn | Import a CSV (bank/UPI export or the "Daily Transactions" layout) |
| Understand | NLP categoriser (TF-IDF + logistic regression); behaviour-driver model |
| Predict | Month-end spend forecast, budget-crossing day, anomaly detection |
| Recommend | Categories to trim and by how much to land inside budget; what-if scenarios |
| Adapt | Every category correction retrains the categoriser and re-labels similar transactions |

## Status
- Backend (FastAPI + SQLite + ML): done, tested
- Frontend (React + TypeScript dashboard): Overview and Plan & Adapt screens implemented
- Deployment: not done yet

## Run the frontend
```bash
cd frontend
npm install
npm run dev
# http://127.0.0.1:5173
```
On Windows PowerShell, use `npm.cmd` if the execution policy blocks `npm.ps1`.

The frontend opens with the reference demo data. Switch between **Overview** and **Plan & Adapt**
using the header tabs. Charts, budget editing, category corrections, transaction search/filters,
and savings sliders are interactive. Demo budget and transaction corrections persist in this browser.

To use real data, start the backend below, then choose **More options → Connect to backend**
in the frontend. Sign in or create an account and use **Upload data** to import a CSV.
Vite forwards `/api` requests to `http://127.0.0.1:8000`; authentication is stored for the browser session.
Run `npm run build` for the production bundle, and `npm run preview` to preview it.
When deploying the frontend separately, configure your server to forward `/api` to the backend.

## Run the backend
```bash
cd backend
pip install -r requirements.txt
python scripts/make_sample_data.py      # regenerate the bundled synthetic CSVs (optional)
uvicorn app.main:app --reload --port 8000
# API docs: http://localhost:8000/docs
```
Set `DOPPEL_SECRET` to a long random string before deploying. Optional: `DOPPEL_DB` (database path),
`DOPPEL_CORS` (comma-separated allowed origins).

## Tests and evaluation
```bash
cd backend
pytest -q                          # 19 tests: ingest, auth, categoriser, forecast, anomalies, insights, what-if
python scripts/evaluate_ml.py      # measures each model against planted ground truth -> evaluation_results.json
```

## CSV format
Needs a date and an amount. Everything else is optional.
- Columns recognised (case-insensitive): Date; Description / Note / Narration; Amount, or Debit + Credit;
  Income/Expense or Type; Category (used as training labels); Subcategory.
- Dates: `2026-09-06` is read year-first; `06/09/2026` is read day-first (6 September).
- Amount sign: if any amounts are negative, negative = expense and positive = income. If all amounts are positive,
  every row is an expense unless an Income/Expense column says otherwise.

## API
| Method | Path | Purpose |
|---|---|---|
| POST | `/api/auth/register`, `/api/auth/login` | Returns a JWT |
| GET | `/api/me` | Current user |
| POST | `/api/transactions/upload` | Multipart `file`, optional `replace=true` |
| POST | `/api/demo/load?variant=bank\|labelled` | Load the bundled synthetic sample |
| GET | `/api/transactions` | Filters: `month=YYYY-MM`, `category`, `q`, `limit`, `offset` |
| PATCH | `/api/transactions/{id}` | `{"category": "Food"}` — correct a label; retrains the model |
| DELETE | `/api/transactions` | Remove all of the user's transactions |
| GET | `/api/dashboard` | Forecast, category split, anomalies, insights, recommendations |
| POST | `/api/whatif` | `{"cuts": {"Food": 20}}` — percent cuts to expected remaining spend |
| PUT | `/api/budget` | `{"monthly_budget": 40000}` |
| GET | `/api/ml/status` | Label sources, user corrections, cross-validated categoriser accuracy |
| GET | `/api/categories` | Distinct expense categories |

All routes except `/api/health` and the auth routes need `Authorization: Bearer <token>`.

## The ML, in plain terms
- **Categoriser:** keyword rules label the obvious merchants (Swiggy → Food). A TF-IDF + logistic regression model
  learns from those labels, any imported labels, and your corrections (weighted 3x), then labels the rest.
  Low-confidence rows show as "Other" until you correct them.
- **Forecast:** learns your own spending curve from complete previous months (how much you usually still spend
  after day *d*) and averages an additive and a multiplicative estimate. Falls back to run-rate with no history.
- **Anomalies:** Isolation Forest, reporting only spends at least 3x the category's median.
- **Insights (the "strange requirement"):** a regularised gradient-boosting model predicts daily discretionary
  spend from weekday and days-since-payday (or day of month). Permutation importance, averaged over 5 folds of
  held-out days, decides which patterns are reported. Effect sizes are then measured from your data. Rent, bills
  and subscriptions are excluded because they are fixed, not behaviour.
- **What-if / recommend:** applies percentage cuts to the spend still expected this month, split by your
  historical category mix (one-off spikes trimmed).

## Results on the bundled sample (synthetic data)
The sample has planted behaviour, so these show the models can recover real signal. They are **not** evidence of
accuracy on real bank data.
- Anomalies: 3 of 3 planted one-off purchases found, 0 false positives
- Forecast: 7.4% average error across 9 backtests (3 months × day 10/15/20); a plain run-rate gets 65.7%,
  because rent lands early in the month
- Categoriser: rule-labelled rows 100% correct. Unknown merchants start as "Other"; after 5 corrections overall
  accuracy is 84.5%, after 10 it is 89.4%, after 14 it is 100% (the sample has only ~10 unknown merchants)
- Insights: found weekends ≈ 2.9x (extra from Food) and post-payday ≈ 2.4x (extra from Shopping). Cross-validated
  R² of the daily model is 0.11, which is low because single days are noisy. The insight is about a pattern, not
  about predicting any one day.

## Data
`backend/sample_data/` holds synthetic stand-ins generated by `scripts/make_sample_data.py`. The real Kaggle
"Daily Transactions" file was not downloaded in the build environment, so its exact column names were taken from
a project description and are unverified. The loader is flexible, but test it with the real file.
