"""Trusted, versioned model bundle format shared by Colab and the registry."""
import hashlib
import io
import json
import math
import platform
import re
from importlib import metadata
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import joblib
import pandas as pd

from deliverywatch.features import CATEGORICAL, FEATURES, NUMERIC
from deliverywatch.training import probabilities

PACKAGE_NAMES = ["numpy", "scipy", "pandas", "scikit-learn", "joblib"]
SCHEMA = {column: ("string or null" if column in CATEGORICAL else "number or null")
          for column in FEATURES}


def versions():
    return {package: metadata.version(package) for package in PACKAGE_NAMES}


def json_bytes(value):
    return json.dumps(value, indent=2, allow_nan=False).encode()


def digest(payload):
    return hashlib.sha256(payload).hexdigest()


def clean_record(row):
    return {column: None if pd.isna(row[column]) else (
        str(row[column]) if column in CATEGORICAL else float(row[column])
    ) for column in FEATURES}


def reference_profile(frame):
    profile = {}
    for column in FEATURES:
        values = frame[column].dropna()
        missing = float(frame[column].isna().mean())
        if column in NUMERIC:
            edges = sorted({float(value) for value in values.quantile([0.2, 0.4, 0.6, 0.8]).dropna()})
            profile[column] = {"missing": missing, "edges": edges}
        else:
            profile[column] = {"missing": missing, "levels": sorted(str(value) for value in values.unique())}
        profile[column]["distribution"] = distribution(frame[column], profile[column])
    return profile


def distribution(series, profile):
    from bisect import bisect_right

    if "edges" in profile:
        keys = [str(index) for index in range(len(profile["edges"]) + 1)]
        assigned = [str(bisect_right(profile["edges"], value)) for value in series.dropna()]
    else:
        keys = [*profile["levels"], "__other__"]
        assigned = [str(value) if str(value) in keys else "__other__" for value in series.dropna()]
    counts = pd.Series(assigned, dtype=str).value_counts()
    base = len(assigned) or 1
    return {key: float(counts.get(key, 0) / base) for key in keys}


def write_bundle(path, model, model_name, train, metrics, splits, fingerprint, git_revision,
                 replay_frame=None):
    buffer = io.BytesIO()
    joblib.dump(model, buffer)
    example = clean_record(train.iloc[0])
    payloads = {
        "pipeline.joblib": buffer.getvalue(),
        "metrics.json": json_bytes(metrics),
        "reference.json": json_bytes(reference_profile(train)),
    }
    if replay_frame is not None:
        columns = ["order_id", "approved_at", "promised_at", "delivered_at", "late", "score", *FEATURES]
        historical = replay_frame[columns].sort_values("order_id").copy()
        historical["order_id"] = [f"OL-{index:06d}" for index in range(1, len(historical) + 1)]
        payloads["replay.csv"] = historical.to_csv(index=False).encode()
    manifest = {
        "bundle_version": 1,
        "source": "olist",
        "model_name": model_name,
        "dataset_fingerprint": fingerprint,
        "git_revision": git_revision,
        "dependencies": versions(),
        "python": platform.python_version(),
        "split_dates": splits,
        "input_schema": SCHEMA,
        "example": {"input": example, "expected_score": float(probabilities(model, [example])[0])},
        "sha256": {filename: digest(payload) for filename, payload in payloads.items()},
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(path, "w", ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json_bytes(manifest))
        for filename, payload in payloads.items():
            archive.writestr(filename, payload)
    return manifest


def read_bundle(path, *, trusted=False):
    if not trusted:
        raise ValueError("Model ZIP contains executable pickle data. Use --trusted only for your own export.")
    required = {"manifest.json", "pipeline.joblib", "metrics.json", "reference.json"}
    with ZipFile(path) as archive:
        files = set(archive.namelist())
        if len(files) != len(archive.namelist()) or not required <= files <= required | {"replay.csv"}:
            raise ValueError("Unexpected bundle contents")
        manifest = json.loads(archive.read("manifest.json"))
        if manifest["bundle_version"] != 1 or manifest["input_schema"] != SCHEMA:
            raise ValueError("Bundle schema mismatch")
        if manifest["dependencies"] != versions():
            raise ValueError("Install matching pinned model dependencies")
        if (manifest["source"] != "olist" or manifest["model_name"] not in {"logistic", "forest"}
                or not re.fullmatch(r"[a-f0-9]{64}", manifest["dataset_fingerprint"])):
            raise ValueError("Missing Olist provenance")
        if set(manifest["sha256"]) != files - {"manifest.json"}:
            raise ValueError("Bundle checksum manifest mismatch")
        payloads = {name: archive.read(name) for name in files - {"manifest.json"}}
        for name, payload in payloads.items():
            if digest(payload) != manifest["sha256"][name]:
                raise ValueError(f"Checksum mismatch for {name}")
    model = joblib.load(io.BytesIO(payloads["pipeline.joblib"]))
    example = manifest["example"]
    verify_example(model, example)
    return {
        "manifest": manifest, "model": model, "metrics": json.loads(payloads["metrics.json"]),
        "reference": json.loads(payloads["reference.json"]), "replay": payloads.get("replay.csv"),
    }


def verify_example(model, example):
    if set(example["input"]) != set(FEATURES):
        raise ValueError("Example input does not match feature schema")
    score = float(probabilities(model, [example["input"]])[0])
    if not 0 <= score <= 1 or not math.isclose(
        score, example["expected_score"], rel_tol=1e-7, abs_tol=1e-9
    ):
        raise ValueError("Example score mismatch")
    return score
