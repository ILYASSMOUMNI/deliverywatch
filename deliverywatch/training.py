"""Fit candidate models and lock selection before accessing the test labels."""
import json
from pathlib import Path

from sklearn.compose import ColumnTransformer
from sklearn.dummy import DummyClassifier
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

from deliverywatch.evaluation import replay
from deliverywatch.features import CATEGORICAL, NUMERIC, feature_frame, labeled_at

SEED = 42
DEFAULT_SPLITS = Path(__file__).resolve().parents[1] / "splits" / "olist.json"


def preprocessor():
    return ColumnTransformer([
        ("numeric", make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                                  StandardScaler()), NUMERIC),
        ("categorical", make_pipeline(
            SimpleImputer(strategy="constant", fill_value="missing"),
            OneHotEncoder(handle_unknown="ignore", sparse_output=False),
        ), CATEGORICAL),
    ])


def model_pipeline(name):
    models = {
        "dummy": DummyClassifier(strategy="prior"),
        "logistic": LogisticRegression(max_iter=1000, random_state=SEED),
        "forest": RandomForestClassifier(
            n_estimators=120, max_depth=8, min_samples_leaf=25, random_state=SEED, n_jobs=2
        ),
    }
    return make_pipeline(preprocessor(), models[name])


def fit_model(name, frame):
    return model_pipeline(name).fit(feature_frame(frame), frame.late.astype(int))


def probabilities(model, frame):
    return model.predict_proba(feature_frame(frame))[:, list(model.classes_).index(1)]


def select_model(frame, split):
    train, train_counts = labeled_at(frame, split["train_start"], split["validation_start"],
                                     split["validation_start"])
    validation, val_counts = labeled_at(frame, split["validation_start"], split["validation_end"],
                                        split["test_start"])
    results = {}
    for name in ("dummy", "logistic", "forest"):
        model = fit_model(name, train)
        results[name] = replay(validation, probabilities(model, validation), split["daily_budget"])
    forest_gain = results["forest"]["ml"]["late_caught"] - results["logistic"]["ml"]["late_caught"]
    winner = "forest" if forest_gain >= split["challenger_min_catch_gain"] else "logistic"
    return winner, train, validation, results, {"train": train_counts, "validation": val_counts}


def finish_test(frame, split, winner):
    fit, fit_counts = labeled_at(frame, split["train_start"], split["test_start"], split["test_start"])
    model = fit_model(winner, fit)
    test, test_counts = labeled_at(frame, split["test_start"], split["test_end"], split["test_as_of"])
    scores = probabilities(model, test)
    results = replay(test, scores, split["daily_budget"])
    return model, fit, test.assign(score=scores), results, {"refit": fit_counts, "test": test_counts}


def read_splits(path=DEFAULT_SPLITS):
    split = json.loads(Path(path).read_text(encoding="utf-8"))
    boundaries = [
        "train_start", "validation_start", "validation_end", "test_start", "test_end", "test_as_of",
    ]
    for left, right in zip(boundaries, boundaries[1:]):
        if split[left] >= split[right]:
            raise ValueError(f"{left} must precede {right}")
    if not split["test_end"] < split["operations_cutoff"] < split["operations_end"] < split["test_as_of"]:
        raise ValueError("The later operations windows must follow the locked test period")
    return split
