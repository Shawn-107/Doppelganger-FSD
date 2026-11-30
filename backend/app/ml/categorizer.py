"""NLP transaction categoriser.

Cold start: keyword rules label the obvious merchants (weak labels).
Learning: TF-IDF (character n-grams) + logistic regression is trained on every labelled row
(imported labels, rule labels, and the user's own corrections, weighted 3x).
Adapt: each user correction retrains the model and re-labels the rows it was unsure about.
"""
import re
from typing import List, Optional, Sequence, Tuple

import numpy as np
from sklearn.feature_extraction.text import HashingVectorizer, TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.pipeline import Pipeline

# Money moved between your own accounts, or into savings and investments. It is not counted as spending.
TRANSFERS = "Transfers"
TRANSFER_NAMES = {"transfer", "transfers", "transfer-out", "transfer-in", "account transfer", "self transfer",
                  "savings", "saving", "investment", "investments"}

# Order matters: the first matching category wins.
RULES = {
    TRANSFERS: ["mutual fund", "sip", "recurring deposit", "fixed deposit", "self transfer", "own account",
                "to savings", "savings account", "esavings", "save the change", "ppf", "zerodha", "groww",
                "trading212", "credit card payment"],
    "Groceries": ["bigbasket", "blinkit", "zepto", "dmart", "grocery", "supermarket", "instamart",
                  "reliance fresh", "more retail", "vegetable", "milk"],
    "Subscriptions": ["netflix", "spotify", "prime video", "hotstar", "youtube premium",
                      "subscription", "icloud", "chatgpt", "openai"],
    "Rent": ["rent", "landlord", "house rent"],
    "Bills": ["electricity", "bescom", "airtel", "jio", "vodafone", "broadband", "postpaid",
              "recharge", "water bill", "gas bill", "insurance", "emi"],
    "Health": ["pharmacy", "apollo", "medplus", "hospital", "clinic", "doctor", "diagnostic",
               "dental", "pharmeasy", "1mg", "cult.fit", "gym"],
    "Education": ["tuition", "udemy", "coursera", "college fee", "university", "exam fee"],
    "Transport": ["uber", "ola", "rapido", "metro", "irctc", "redbus", "petrol", "fuel", "diesel",
                  "fastag", "parking", "cab", "bmtc"],
    "Entertainment": ["pvr", "inox", "bookmyshow", "cinema", "movie", "steam", "concert"],
    "Shopping": ["amazon", "flipkart", "myntra", "ajio", "nykaa", "meesho", "decathlon", "croma"],
    "Food": ["swiggy", "zomato", "restaurant", "cafe", "coffee", "chai", "pizza", "burger",
             "dominos", "kfc", "mcdonald", "biryani", "bakery", "starbucks", "dining", "food"],
}
_COMPILED = {cat: [re.compile(r"\b" + re.escape(k) + r"\b") for k in kws] for cat, kws in RULES.items()}

CONFIDENCE_THRESHOLD = 0.35
# How alike (cosine similarity, 0-1) a description must be to some labelled one before the model may label it.
SIMILARITY_THRESHOLD = 0.3  # chosen with scripts/tune_categoriser.py
SOURCE_WEIGHTS = {"user": 3.0, "imported": 1.0, "rule": 0.7}


def rule_category(text: str) -> Optional[str]:
    t = str(text).lower()
    for cat, patterns in _COMPILED.items():
        if any(p.search(t) for p in patterns):
            return cat
    return None


def normalise_category(name: str) -> str:
    """One spelling per category: 'savings', 'Investment' and 'Transfer-Out' all mean Transfers."""
    name = name.strip()
    return TRANSFERS if name.lower() in TRANSFER_NAMES else name.title()


def clean_text(text: str) -> str:
    t = str(text).lower()
    t = re.sub(r"@\w+", " ", t)
    t = re.sub(r"\b(upi|imps|neft|pos|ref|txn|payment|paid|to|from|dr|cr|ach|nach|order|trip)\b", " ", t)
    t = re.sub(r"[^a-z&.\s]", " ", t)
    return re.sub(r"\s+", " ", t).strip()


# For likeness, every letter pattern in a description must count. The classifier's vectoriser would silently drop
# patterns it has never seen, making an unfamiliar description look like whatever little it shares.
_SHAPES = HashingVectorizer(analyzer="char_wb", ngram_range=(2, 4), binary=True, alternate_sign=False,
                            n_features=2 ** 18)


class Categorizer:
    def __init__(self):
        self.pipe: Optional[Pipeline] = None
        self.examples = None  # vectors of the distinct labelled descriptions

    def fit(self, texts: Sequence[str], labels: Sequence[str], weights: Optional[Sequence[float]] = None) -> bool:
        labels = list(labels)
        X = [clean_text(t) for t in texts]
        # Nothing to learn from one class, or from descriptions with no letters at all.
        if len(set(labels)) < 2 or not any(X):
            self.pipe = None
            return False
        pipe = Pipeline([
            ("tfidf", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True)),
            ("clf", LogisticRegression(max_iter=2000, C=10.0)),
        ])
        if weights is not None:
            pipe.fit(X, labels, clf__sample_weight=np.asarray(weights, dtype=float))
        else:
            pipe.fit(X, labels)
        self.pipe = pipe
        self.examples = _SHAPES.transform(sorted({x for x in X if x}))
        return True

    def predict(self, texts: Sequence[str]) -> List[Tuple[str, float]]:
        if self.pipe is None:
            return [("Other", 0.0)] * len(texts)
        proba = self.pipe.predict_proba([clean_text(t) for t in texts])
        idx = proba.argmax(axis=1)
        classes = self.pipe.classes_
        return [(str(classes[i]), float(proba[r, i])) for r, i in enumerate(idx)]

    def similarity(self, texts: Sequence[str]) -> np.ndarray:
        """For each text, its likeness to the closest labelled description."""
        if self.pipe is None:
            return np.zeros(len(texts))
        cleaned = [clean_text(t) for t in texts]
        unique = sorted(set(cleaned))
        vectors = _SHAPES.transform(unique)
        best = {}
        for start in range(0, len(unique), 500):  # in batches, to bound memory on large imports
            closest = (vectors[start:start + 500] @ self.examples.T).max(axis=1).toarray().ravel()
            best.update(zip(unique[start:start + 500], closest))
        return np.array([best[t] for t in cleaned])

    def decide(self, texts: Sequence[str]) -> List[Tuple[str, float]]:
        """The category to show for each text, with the classifier's probability. 'Other' when unsure:
        the probability is low, or the description is unlike anything the model has learned from. A classifier
        always prefers one of its known categories, however unfamiliar the text, so both checks are needed."""
        predicted = self.predict(texts)
        alike = self.similarity(texts)
        return [(label if conf >= CONFIDENCE_THRESHOLD and sim >= SIMILARITY_THRESHOLD else "Other", conf)
                for (label, conf), sim in zip(predicted, alike)]


def cv_accuracy(texts: Sequence[str], labels: Sequence[str]) -> Optional[float]:
    """Cross-validated accuracy on classes with at least 3 examples, or None if too little data."""
    labels = np.asarray(list(labels))
    texts = np.asarray([clean_text(t) for t in texts])
    labels, texts = labels[texts != ""], texts[texts != ""]
    values, counts = np.unique(labels, return_counts=True)
    keep = np.isin(labels, values[counts >= 3])
    if keep.sum() < 15 or len(np.unique(labels[keep])) < 2:
        return None
    y, X = labels[keep], texts[keep]
    n_splits = int(min(5, min(np.unique(y, return_counts=True)[1])))
    pipe = Pipeline([
        ("tfidf", TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), sublinear_tf=True)),
        ("clf", LogisticRegression(max_iter=2000, C=10.0)),
    ])
    scores = cross_val_score(pipe, X, y, cv=StratifiedKFold(n_splits, shuffle=True, random_state=0))
    return float(scores.mean())
