# Spending Doppelgänger

An AI twin of your spending: it learns your money habits from transactions, predicts where the month will
end, flags unusual spends, and recommends what to cut. Built for the "Digital Doppelgänger" brief.

**Learn → Understand → Predict → Recommend → Adapt**

| Stage | What the system does |
|---|---|
| Learn | Import a CSV (bank/UPI export or the "Daily Transactions" layout) |
| Understand | NLP categoriser (TF-IDF + logistic regression); behaviour-driver model |
| Predict | Month-end spend forecast, budget-crossing day, anomaly detection, and **Twin vs you**: how close earlier forecasts came |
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
using the header tabs. Demo budget and transaction corrections persist in this browser. The demo's figures are
fixed examples, not model output.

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
- **Transfers:** rows categorised as Transfer, Savings or Investment (or marked Transfer-Out / Transfer-In), and
  descriptions such as `SIP`, `mutual fund` or `self transfer`, become **Transfers**. They are listed but left out of
  spending, income, forecasts and insights. You can move any expense into or out of Transfers.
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
| GET | `/api/dashboard` | Forecast, category split, anomalies, insights, recommendations, `twin_history`, `transfers_this_month` |
| POST | `/api/whatif` | `{"cuts": {"Food": 20}}` — percent cuts to expected remaining spend |
| PUT | `/api/budget` | `{"monthly_budget": 40000}` |
| GET | `/api/ml/status` | Label sources, user corrections, cross-validated categoriser accuracy |
| GET | `/api/categories` | Built-in expense categories plus any in your data |

All routes except `/api/health` and the auth routes need `Authorization: Bearer <token>`.

## The ML, in plain terms
- **Categoriser:** keyword rules label the obvious merchants (Swiggy → Food). A TF-IDF + logistic regression model
  learns from those labels, any imported labels, and your corrections (weighted 3x), then labels the rest.
  A row shows as "Other" when the model's probability is low **or** its description is unlike anything labelled so
  far (similarity below 0.3). **Needs review** lists these. The threshold was chosen with
  `python scripts/tune_categoriser.py`.
- **Forecast:** learns your own spending curve from complete previous months (how much you usually still spend
  after day *d*) and averages an additive and a multiplicative estimate. Falls back to run-rate with no history.
- **Twin vs you:** for up to 12 past months, repeats the forecast as of the 15th using only earlier transactions and
  compares it with what was spent, and with simply assuming a usual month. Needs three complete months.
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
- Anomalies: all 3 planted one-off purchases found. Right after loading, the app also flags two clothing purchases
  that are still labelled "Other"; the evaluation run, which corrects labels first, flags only the 3.
- Forecast: 7.4% average error across 9 backtests (3 months × day 10/15/20); a plain run-rate gets 65.7%,
  because rent lands early in the month
- Twin vs you (3 months, day 15): the twin is typically off by 11%, a "usual month" guess by 10%. On this sample the
  twin does **not** beat the simple guess at day 15.
- Categoriser: rule-labelled rows 100% correct. Unknown merchants start as "Other" (74.8% overall); after 5
  corrections overall accuracy is 82.4%, after 10 it is 89.4%, after 14 it is 100% (the sample has only ~10 unknown
  merchants). The "Categoriser accuracy" shown in the app is cross-validated on rows already labelled by rules,
  imports and you, so it reads higher than accuracy on unseen merchants.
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

Expense totals matched an independent count exactly on both. Transfers, savings and investments were 47% (MoneyData)
and 55% (household) of outgoing money; the app now leaves them out of spending.

**Month-end forecast**, median error over forecasts made on days 10, 15 and 20 of each past month. "Typical month"
guesses the median of up to six earlier months; "run-rate" extends the month's average daily spend.

| Dataset | This app | Typical month | Run-rate |
|---|---|---|---|
| Household (40 months) | 17.2% | 25.6% | 46.6% |
| MoneyData (81 months) | 10.1% | 14.1% | 43.6% |

Actual spending fell inside the forecast range only 65–70% of the time.

**Twin vs you panel** (last 12 months, day 15 only)

| Dataset | Twin typically off by | "Usual month" off by |
|---|---|---|
| Household | 13.5% | 27.2% |
| MoneyData | 10.4% | 8.2% (better than the twin) |

**Categoriser**

| Test | Household | MoneyData |
|---|---|---|
| Learn from the first 70% of labelled rows, label the rest | 77% | 82% |
| ...on descriptions never seen before | 51% | 39% |
| Accuracy the app itself displays | 85% | 97% |
| File with no categories: shown as "Other" | 56% | 41% |
| File with no categories: model's own labels that were right | 51% | 47% |

The last row counts only categories that both the file and the app have. Before the similarity check, MoneyData showed
0.2% as "Other" and 33% of the model's labels were right; the check costs under 1 point in the first test. The
threshold was chosen using these datasets, so these scores are somewhat optimistic.

**Known weaknesses seen on real data**
- With no categories in the file, about half of the labels the model does give are wrong. Correct them in the app.
- Keyword rules follow the app's own grouping. On the household file they often differ from its labels, mainly
  because it files milk and groceries under Food and phone recharges under Subscription.
- A transfer is recognised only from its category, type or a known keyword. Others still count as spending.
- Insights can change between the first and second half of a history.
- Unusual spends have no ground truth here, so their accuracy is unknown.
- Amounts are always shown in rupees.

## Data
`backend/sample_data/` holds synthetic stand-ins generated by `scripts/make_sample_data.py`. Real datasets are
downloaded by the evaluation script and are not stored in this repository.
