"""Later-cohort monitoring and fail-closed promotion policy."""
import math
import os
from contextlib import contextmanager
from pathlib import Path

import pandas as pd
import requests
from sqlalchemy import select, text

from deliverywatch.artifacts import clean_record, distribution, reference_profile, versions
from deliverywatch.db import Order, Score
from deliverywatch.evaluation import replay
from deliverywatch.evidence import revision
from deliverywatch.features import FEATURES, load_olist, labeled_at
from deliverywatch.training import fit_model, probabilities, read_splits


@contextmanager
def registry_lock(sessions):
    with sessions.begin() as db:
        if db.bind.dialect.name == "postgresql":
            db.execute(text("SELECT pg_advisory_xact_lock(3947102)"))
        yield


def serving_probe(version, inputs):
    base = os.getenv("INTERNAL_API_URL", "http://127.0.0.1:8000")
    secret = os.getenv("JWT_SECRET", "deliverywatch-local-development-change-me")
    response = requests.post(
        f"{base}/internal/model-probe", json={"version": str(version), "inputs": inputs},
        headers={"X-Service-Token": secret}, timeout=35,
    )
    response.raise_for_status()
    data = response.json()
    if data["version"] != str(version):
        raise ValueError("Serving returned a different version")
    return data["scores"]


def change_champion(registry, candidate, incumbent, example, probe=serving_probe):
    """Promote or roll back only after the target version passes the serving check."""
    current = registry.champion()
    if current != incumbent:
        return "kept: champion changed during evaluation"
    try:
        scores = probe(candidate, [example["input"]])
        if len(scores) != 1 or not 0 <= scores[0] <= 1 or not math.isclose(
            scores[0], example["expected_score"], rel_tol=1e-7, abs_tol=1e-9
        ):
            return "kept: serving score did not match the registered example"
    except Exception as error:
        return f"kept: FastAPI serving check failed ({type(error).__name__})"
    if registry.champion() != incumbent:
        return "kept: champion changed during the serving check"
    registry.set_champion(candidate)
    return f"champion set to {candidate}"


def drift_report(frame, baseline):
    report = {}
    for column in FEATURES:
        ref = baseline[column]
        current = distribution(frame[column], ref)
        distance = sum(abs(current[key] - value) for key, value in ref["distribution"].items()) / 2
        missing_rate = float(frame[column].isna().mean())
        report[column] = {"distance": distance, "missing": missing_rate,
                          "missing_increase": missing_rate - ref["missing"]}
    return report


def loaded_batch(db, as_of):
    records = db.execute(select(Order, Score).join(Score).where(
        Order.source == "operations", Score.context == "operations", Order.approved_at < as_of,
    ).order_by(Score.scored_at, Score.id)).all()
    latest = {order.id: (order, score) for order, score in records}
    return pd.DataFrame([
        {"order_id": order.id, "approved_at": order.approved_at, "promised_at": order.promised_at,
         "observed_at": order.label_observed_at,
         "late": order.late if order.label_observed_at and order.label_observed_at < as_of else None,
         "version": score.version, "score": score.probability, **score.feature_snapshot}
        for order, score in latest.values()
    ])


def settings():
    return {
        "min_new": int(os.getenv("RETRAIN_MIN_NEW_LABELS", "300")),
        "min_holdout": int(os.getenv("RETRAIN_MIN_HOLDOUT", "150")),
        "drift": float(os.getenv("DRIFT_THRESHOLD", "0.20")),
        "missing": float(os.getenv("MISSING_RATE_INCREASE", "0.10")),
        "min_ap_gain": float(os.getenv("RETRAIN_MIN_AP_GAIN", "0.005")),
        "min_coverage": float(os.getenv("RETRAIN_MIN_LABEL_COVERAGE", "0.80")),
    }


def gate_candidate(incumbent, candidate, min_ap_gain):
    if candidate["ml"]["late_caught"] < incumbent["ml"]["late_caught"]:
        return "kept: candidate caught fewer late orders at the daily review budget"
    if candidate["average_precision"] - incumbent["average_precision"] < min_ap_gain:
        return "kept: candidate did not reach the required average precision improvement"
    return None


def monitor_and_retrain(sessions, registry, dataset, *, as_of=None, force=False, probe=serving_probe):
    split = read_splits()
    cutoff = pd.Timestamp(split["operations_cutoff"])
    as_of = pd.Timestamp(as_of or split["test_as_of"])
    if as_of <= cutoff:
        raise ValueError("Monitoring as-of must follow the fitting cutoff")
    limits = settings()
    incumbent = registry.champion()
    result = {"incumbent": incumbent, "as_of": as_of.isoformat(),
              "training_cutoff": cutoff.isoformat(), "limits": limits}
    if incumbent is None:
        return result | {"decision": "kept: no registered champion; import the trusted Olist bundle first"}
    with sessions() as db:
        batch = loaded_batch(db, as_of)
    if batch.empty:
        return result | {"decision": "kept: no replayed operations batch with score snapshots"}
    base = registry.read_artifact(incumbent, "reference.json")
    manifest = registry.read_artifact(incumbent, "manifest.json")
    last_cutoff = pd.Timestamp(manifest.get("fit_cutoff", split["test_start"]))
    drift = drift_report(batch, base)
    recent = batch.loc[batch.approved_at.lt(cutoff) & batch.observed_at.lt(cutoff)
                       & batch.observed_at.ge(last_cutoff) & batch.late.notna()].copy()
    window = batch.loc[batch.approved_at.ge(cutoff)]
    holdout = window.loc[window.late.notna()].copy()
    coverage = len(holdout) / len(window) if len(window) else 0
    observed = batch.loc[batch.late.notna()].copy()
    by_version = {
        str(version): replay(group, group.score, split["daily_budget"])
        for version, group in observed.groupby("version")
    }
    result.update(
        drift=drift, batch_orders=len(batch), observed=len(observed), unresolved=len(batch) - len(observed),
        observed_performance=by_version, new_train_labels=len(recent), holdout_labels=len(holdout),
        holdout_coverage=coverage,
    )
    drift_trigger = any(item["distance"] >= limits["drift"]
                        or item["missing_increase"] >= limits["missing"] for item in drift.values())
    result["trigger"] = "manual" if force else "data drift or missingness" if drift_trigger else "none"
    if not force and not drift_trigger:
        return result | {"decision": "kept: configured drift and missingness triggers did not fire"}
    if (len(recent) < limits["min_new"] or len(holdout) < limits["min_holdout"]
            or coverage < limits["min_coverage"] or holdout.late.nunique() < 2):
        return result | {"decision": "kept: insufficient mature new labels or holdout coverage"}
    if last_cutoff >= cutoff:
        return result | {"decision": "kept: champion already trained through this cutoff"}
    if not Path(dataset).exists():
        return result | {"decision": "kept: Olist training snapshot is missing"}
    frame, fingerprint = load_olist(dataset)
    if fingerprint != manifest["dataset_fingerprint"]:
        return result | {"decision": "kept: training snapshot differs from the registered Olist data"}
    base_fit, _ = labeled_at(frame, split["train_start"], split["test_start"], cutoff)
    if base_fit.empty:
        return result | {"decision": "kept: no approved Olist training rows before the cutoff"}
    fit = pd.concat([base_fit, recent], ignore_index=True)
    model_name = manifest["model_name"]
    candidate = fit_model(model_name, fit)
    incumbent_metrics = replay(holdout, probabilities(registry.load(incumbent), holdout), split["daily_budget"])
    candidate_metrics = replay(holdout, probabilities(candidate, holdout), split["daily_budget"])
    result.update(incumbent_comparison=incumbent_metrics, candidate_comparison=candidate_metrics)
    failed_gate = gate_candidate(incumbent_metrics, candidate_metrics, limits["min_ap_gain"])
    if failed_gate:
        return result | {"decision": failed_gate}
    example = clean_record(holdout.iloc[0])
    example_score = float(probabilities(candidate, [example])[0])
    candidate_manifest = {
        "source": "olist", "dataset_fingerprint": fingerprint, "git_revision": os.getenv("GIT_REVISION") or revision(),
        "model_name": model_name, "fit_cutoff": cutoff.isoformat(), "input_schema": manifest["input_schema"],
        "split_dates": split, "dependencies": versions(),
        "example": {"input": example, "expected_score": example_score},
    }
    with registry_lock(sessions):
        if registry.champion() != incumbent:
            return result | {"decision": "kept: champion changed during evaluation"}
        version = registry.register(candidate, candidate_manifest, {
            "average_precision": candidate_metrics["average_precision"],
            "late_caught": candidate_metrics["ml"]["late_caught"], **result,
        }, reference_profile(fit), "retrain-candidate")
        decision = change_champion(registry, version, incumbent, candidate_manifest["example"], probe)
    return result | {"candidate_version": version, "decision": decision}
