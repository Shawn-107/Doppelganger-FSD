"""The model labels what resembles something it has learned, and says "Other" about the rest."""
import os
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
sys.path.insert(0, ROOT)

from app.ml.categorizer import Categorizer  # noqa: E402

TEXTS = ["UPI/SWIGGY/1", "UPI/ZOMATO/2", "UPI/UBER TRIP/3", "UPI/RAPIDO/4"] * 5
LABELS = ["Food", "Food", "Transport", "Transport"] * 5


def trained():
    model = Categorizer()
    assert model.fit(TEXTS, LABELS)
    return model


def test_a_familiar_description_is_labelled():
    labels = [label for label, _ in trained().decide(["UPI/SWIGGY/999", "UPI/UBERTRIP/5"])]
    assert labels == ["Food", "Transport"]


def test_an_unfamiliar_description_is_other_even_though_the_classifier_has_a_guess():
    model = trained()
    texts = ["QXJVKW LTD", "ASSURANT INTER", "BORIS REMOVALS"]
    assert all(guess in {"Food", "Transport"} for guess, _ in model.predict(texts))
    assert [label for label, _ in model.decide(texts)] == ["Other"] * 3


def test_similarity_runs_from_nothing_to_identical():
    alike = trained().similarity(["UPI/SWIGGY/12345", "qxjvkw", ""])
    assert alike[0] > 0.99 and alike[1] < 0.2 and alike[2] == 0


def test_an_untrained_model_says_other():
    model = Categorizer()
    assert not model.fit(["a", "b"], ["Food", "Food"])
    assert model.decide(["anything"]) == [("Other", 0.0)]


def test_large_inputs_are_handled_in_batches():
    texts = [f"merchant {chr(97 + i % 26)}{chr(97 + i // 26 % 26)}{chr(97 + i // 676)}" for i in range(1300)]
    assert len(trained().decide(texts)) == 1300
