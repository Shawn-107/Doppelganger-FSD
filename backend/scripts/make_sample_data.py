"""Generates synthetic stand-in data shaped like the 'Daily Transactions' dataset.

Writes two files from the SAME transactions (same row order):
  sample_data/daily_transactions_sample.csv  -> labelled (Category column present)
  sample_data/bank_statement_sample.csv      -> unlabelled bank-style export (Date, Description, Amount)

Planted behaviour (so the models have something real to find): weekend food spending, a shopping burst
right after payday, and three one-off large purchases. Ground truth is the labelled file.
"""
import os
import random
from datetime import date, timedelta

import pandas as pd

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "sample_data")
START, END = date(2026, 6, 1), date(2026, 11, 14)

MERCHANTS = {
    "Food": (["SWIGGY", "ZOMATO", "DOMINOS PIZZA", "STARBUCKS", "CHAI POINT"],
             ["MEGHANA BIRYANI HOUSE", "ANNAS MESS", "MTR 1924", "TOIT BREWPUB", "TRUFFLES BLR"]),
    "Groceries": (["BIGBASKET", "BLINKIT", "ZEPTO", "DMART"], ["SRI KRISHNA STORES", "FRESH N FRUITS"]),
    "Transport": (["UBER TRIP", "OLA CABS", "RAPIDO"], ["NAMMA YATRI", "BLUSMART"]),
    "Shopping": (["AMAZON PAY", "FLIPKART", "MYNTRA", "AJIO"], ["LIFESTYLE STORES", "MAX FASHION"]),
    "Entertainment": (["PVR CINEMAS", "BOOKMYSHOW"], ["TIMEZONE GAMES", "PLAYO BADMINTON"]),
    "Health": (["APOLLO PHARMACY", "MEDPLUS"], ["NOVA DIAGNOSTICS", "DR RAO CLINICS"]),
}
ONE_OFFS = {
    date(2026, 7, 19): ("APOLLO HOSPITALS", "Health", 12500),
    date(2026, 9, 6): ("IRCTC TRAVEL BOOKING", "Transport", 6400),
    date(2026, 10, 11): ("AMAZON LAPTOP BAG", "Shopping", 8999),
}


def merchant(rng, cat):
    known, unknown = MERCHANTS[cat]
    name = rng.choice(known) if rng.random() < 0.65 else rng.choice(unknown)
    return f"UPI/{name}/{rng.randint(100000, 999999)}"


def generate(seed=7):
    rng = random.Random(seed)
    rows = []

    def add(d, desc, cat, amount, kind="expense"):
        rows.append({"date": d, "description": desc, "category": cat, "amount": round(amount, 2), "kind": kind,
                     "mode": rng.choice(["UPI", "UPI", "Debit Card", "Cash"])})

    d = START
    while d <= END:
        weekend = d.weekday() >= 5
        post_payday = d.day <= 5
        if d.day == 1:
            add(d, "SALARY CREDIT ACME TECH", "Income", 62000, "income")
        if d.day == 3:
            add(d, "HOUSE RENT TRANSFER", "Rent", 18000)
        if d.day == 5:
            add(d, "CULT.FIT GYM MEMBERSHIP", "Health", 1500)
        if d.day == 8:
            add(d, "BESCOM ELECTRICITY BILL", "Bills", rng.randint(1100, 1900))
        if d.day == 12:
            add(d, "AIRTEL POSTPAID BILL", "Bills", 599)
        if d.day == 15:
            add(d, "NETFLIX SUBSCRIPTION", "Subscriptions", 649)
        if d.day == 20:
            add(d, "SPOTIFY SUBSCRIPTION", "Subscriptions", 119)

        if rng.random() < (0.85 if weekend else 0.4):
            amt = rng.uniform(180, 450) * (1.9 if weekend else 1.0)
            add(d, merchant(rng, "Food"), "Food", amt)
            if weekend and rng.random() < 0.5:
                add(d, merchant(rng, "Food"), "Food", rng.uniform(250, 700))
        if rng.random() < 0.28:
            add(d, merchant(rng, "Groceries"), "Groceries", rng.uniform(300, 900))
        if (not weekend) and rng.random() < 0.7:
            add(d, merchant(rng, "Transport"), "Transport", rng.uniform(60, 250))
        if rng.random() < (0.45 if post_payday else 0.05):
            add(d, merchant(rng, "Shopping"), "Shopping", rng.uniform(800, 3000))
        if weekend and rng.random() < 0.3:
            add(d, merchant(rng, "Entertainment"), "Entertainment", rng.uniform(250, 900))
        if rng.random() < 0.04:
            add(d, merchant(rng, "Health"), "Health", rng.uniform(300, 900))
        if d in ONE_OFFS:
            name, cat, amt = ONE_OFFS[d]
            add(d, f"UPI/{name}/{rng.randint(100000, 999999)}", cat, amt)
        d += timedelta(days=1)
    return pd.DataFrame(rows)


def main():
    os.makedirs(OUT, exist_ok=True)
    df = generate()
    labelled = pd.DataFrame({
        "Date": pd.to_datetime(df["date"]).dt.strftime("%d/%m/%Y"),
        "Mode": df["mode"], "Category": df["category"], "Subcategory": "",
        "Note": df["description"], "Amount": df["amount"],
        "Income/Expense": df["kind"].str.title(), "Currency": "INR",
    })
    labelled.to_csv(os.path.join(OUT, "daily_transactions_sample.csv"), index=False)
    signed = df["amount"].where(df["kind"] == "income", -df["amount"])
    bank = pd.DataFrame({"Date": pd.to_datetime(df["date"]).dt.strftime("%Y-%m-%d"),
                         "Description": df["description"], "Amount": signed})
    bank.to_csv(os.path.join(OUT, "bank_statement_sample.csv"), index=False)
    print(f"wrote {len(df)} rows, {df['date'].min()} to {df['date'].max()}")


if __name__ == "__main__":
    main()
