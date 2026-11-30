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
- Backend (FastAPI + SQLite + ML): done, with unit and API tests
- Frontend (React + TypeScript dashboard): Overview and Plan & Adapt screens, with browser tests
- Deployment: packaged as a Docker container and checked in CI; not hosted anywhere yet
- Real data: tested on two public datasets (see [Results on real data](#results-on-real-data))

## Run locally
Start the backend:
```bash
cd backend
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
# API docs: http://localhost:8000/docs
```
Then the frontend, in a second terminal:
```bash
cd frontend
npm install
npm run dev
# http://127.0.0.1:5173
```
On Windows PowerShell, use `npm.cmd` if the execution policy blocks `npm.ps1`.

The frontend opens with the reference demo data. Switch between **Overview** and **Plan & Adapt**
using the header tabs. Demo budget and transaction corrections persist in this browser.

To use your own data, choose **More options → Connect to backend**, create an account, then upload a CSV
or choose **Try sample data**. Vite forwards `/api` requests to `http://127.0.0.1:8000`; sign-in lasts for the
browser session.

## Run in GitHub Codespaces
Use this if your computer cannot run the Python libraries (for example, Windows Smart App Control blocks them).
1. On the repository page, choose **Code → Codespaces → Create codespace on main**.
2. Wait for setup to finish. It installs everything, builds the frontend and starts the app.
3. Open the **Ports** tab and open port `8000` in the browser.

If the page does not load, run `bash .devcontainer/start.sh` in the terminal. Stop the Codespace when you are
done, because running time counts against your GitHub allowance. After pulling new code, run
`bash .devcontainer/setup.sh`, then restart the Codespace.

## Deploy
One container serves both the API and the frontend:
```bash
docker build -t doppelganger .
docker run -p 8000:8000 -v doppel-data:/data doppelganger
# http://localhost:8000
```
The `/data` volume holds the database and the sign-in secret. Without a persistent volume, accounts and data
are lost when the container is replaced. Put the container behind HTTPS before real use.

| Variable | Purpose | Default |
|---|---|---|
| `DOPPEL_SECRET` | Key that signs login tokens | Random, generated once and saved as `secret.key` beside the database |
| `DOPPEL_DB` | Database path | `backend/data/doppel.db` (`/data/doppel.db` in the container) |
| `DOPPEL_CORS` | Comma-separated origins allowed to call the API from another site | The local dev server |
| `DOPPEL_STATIC` | Folder of the built frontend | `frontend/dist` |
| `PORT` | Port the container listens on | `8000` |

## Tests and evaluation
```bash
cd backend
pytest -q                          # ingest, ML modules, API routes, awkward inputs and concurrent use
python scripts/evaluate_ml.py      # measures each model against planted ground truth -> evaluation_results.json

cd ../frontend
npm run build
npx playwright install chromium    # first time only
npm run test:e2e                   # browser tests against the real backend
```
GitHub Actions runs all of these on every push to `main`. It also builds the container, imports the sample into
it and checks that the data survives replacing the container.

## CSV format
Needs a date and an amount. Everything else is optional.
- Columns recognised (case-insensitive): Date; Description / Transaction Description / Note / Narration; Amount, or Debit + Credit;
  Income/Expense or Type; Category (used as training labels); Subcategory. Units in brackets, such as
  `Amount (INR)`, are ignored.
- Dates: `2026-09-06` is read year-first; `06/09/2026` is read day-first (6 September). Times are ignored, and
  rows dated before 1970 or after 2100 are skipped.
- Amounts may be written like `₹1,234`, `Rs. 500` or `500/-`.
- Amount sign: if any amounts are negative, negative = expense and positive = income. If all amounts are positive,
  every row is an expense. An Income/Expense, Type or Dr/Cr column overrides the sign when its values say which
  way the money moved (values such as UPI or NEFT do not).
- Files must be comma-separated, with the column names on the first line.
- Maximum file size: 5 MB. Uploading the same file twice adds its rows twice unless **Replace existing
  transactions** is ticked.

## API
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/health` | Status check |
| POST | `/api/auth/register`, `/api/auth/login` | Returns a JWT |
| GET | `/api/me` | Current user |
| POST | `/api/transactions/upload` | Multipart `file`, optional `replace=true` |
| POST | `/api/demo/load?variant=bank\|labelled` | Load the bundled synthetic sample (replaces your transactions) |
| GET | `/api/transactions` | Filters: `month=YYYY-MM`, `category`, `q`, `limit` (max 500), `offset` |
| PATCH | `/api/transactions/{id}` | `{"category": "Food"}` — correct a label; retrains the model |
| DELETE | `/api/transactions` | Remove all of the user's transactions |
| GET | `/api/dashboard` | Forecast, category split, anomalies, insights, recommendations |
| POST | `/api/whatif` | `{"cuts": {"Food": 20}}` — percent cuts to expected remaining spend |
| PUT | `/api/budget` | `{"monthly_budget": 40000}` |
| GET | `/api/ml/status` | Label sources, user corrections, cross-validated categoriser accuracy |
| GET | `/api/categories` | Built-in expense categories plus any in your data |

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
- Anomalies: all 3 planted one-off purchases found
- Forecast: 7.4% average error across 9 backtests (3 months × day 10/15/20); a plain run-rate gets 65.7%,
  because rent lands early in the month
- Categoriser: rule-labelled rows 100% correct. Unknown merchants start as "Other"; after 5 corrections overall
  accuracy is 84.5%, after 10 it is 89.4%, after 14 it is 100% (the sample has only ~10 unknown merchants).
  The "Categoriser accuracy" shown in the app is cross-validated on rows already labelled by rules, imports and
  you, so it reads higher than accuracy on unseen merchants.
- Insights: found weekends ≈ 2.9x (extra from Food) and post-payday ≈ 2.4x (extra from Shopping). Cross-validated
  R² of the daily model is 0.11, which is low because single days are noisy. The insight is about a pattern, not
  about predicting any one day.

## Results on real data
`python scripts/evaluate_real_data.py` downloads two public datasets and writes `real_data_results.json`. It can
also be run from GitHub: **Actions → Real data evaluation → Run workflow**.
- [MoneyData](https://doi.org/10.17632/dnxtg6n4rv.1) by R. Laramee, University of Nottingham
  ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)): one UK bank account, 2015–2022, 6,567 rows.
  Converted from .xlsx to .csv here, with day and month swapped back in the date cells Excel had misread.
- "Daily Household Transactions" (public Kaggle file, [GitHub mirror](https://github.com/nafisa404/Spendr)):
  one Indian household, 2015–2018, 2,461 rows.

Expense totals matched an independent count exactly on both.

**Month-end forecast**, median error over forecasts made on days 10, 15 and 20 of each past month. "Typical month"
guesses the median of up to six earlier months; "run-rate" extends the month's average daily spend.

| Dataset | This app | Typical month | Run-rate |
|---|---|---|---|
| Household, as imported (41 months) | 14.9% | 27.6% | 53.4% |
| Household, without transfers and investments (40) | 17.2% | 25.6% | 46.6% |
| MoneyData, as imported (81) | 14.6% | 14.8% | 36.3% |
| MoneyData, without savings and investments (81) | 10.1% | 14.1% | 43.6% |

Actual spending fell inside the forecast range only 59–70% of the time.

**Categoriser**
| Test | Household | MoneyData |
|---|---|---|
| Learn from the first 70% of labelled rows, label the rest | 77% | 83% |
| ...on descriptions never seen before | 52% | 42% |
| Accuracy the app itself displays | 85% | 97% |
| Shown as "Other" when the file has no categories | 45% | 0% |

With no categories in MoneyData, the model's own guesses matched the file's labels only 34% of the time (on the
categories the two have in common), yet none were shown as "Other".

**Known weaknesses seen on real data**
- Transfers and investments count as spending: 47–55% of the "expenses" in these files.
- Insights can change between the first and second half of a history.
- Unusual spends have no ground truth here, so their accuracy is unknown.
- Amounts are always shown in rupees.

## Data
`backend/sample_data/` holds synthetic stand-ins generated by `scripts/make_sample_data.py`. Real datasets are
downloaded by the evaluation script and are not stored in this repository.
