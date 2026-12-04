"""Point-in-time budgeted queue replay."""
import numpy as np
import pandas as pd
from sklearn.metrics import average_precision_score


def rank_day(rows, method, budget):
    if method not in {"rule", "ml"} or budget < 1:
        raise ValueError("Select a queue method and a positive budget")
    primary = "days_to_promise" if method == "rule" else "score"
    return sorted(
        (row for row in rows if row.get(primary) is not None),
        key=lambda row: (
            row[primary] if method == "rule" else -row[primary],
            row["approved_at"], row["order_id"],
        ),
    )[:budget]


def replay(frame, scores, budget=20):
    work = frame[["order_id", "approved_at", "promised_at", "days_to_promise", "late"]].copy()
    work["score"] = np.asarray(scores, dtype=float)
    if work.empty or work.late.isna().any() or not np.isfinite(work.score).all():
        raise ValueError("Replay requires observed labels and finite scores for the same cohort")
    work["day"] = work.approved_at.dt.normalize()
    totals = {}
    daily = []
    for day, group in work.groupby("day", sort=True):
        rows = group.to_dict("records")
        record = {"day": day.date().isoformat(), "orders": len(rows), "late_orders": int(group.late.sum())}
        for method in ("ml", "rule"):
            queue = rank_day(rows, method, budget)
            lead = [int(row["days_to_promise"]) for row in queue if row["late"] == 1]
            record[method] = {"reviews": len(queue), "caught": len(lead)}
            totals.setdefault(method, {"reviews": 0, "lead": []})
            totals[method]["reviews"] += len(queue)
            totals[method]["lead"].extend(lead)
        daily.append(record)
    measures = {}
    for method, result in totals.items():
        lead = result["lead"]
        measures[method] = {
            "reviews": result["reviews"],
            "late_caught": len(lead),
            "precision": len(lead) / result["reviews"],
            "lead_days_mean": float(np.mean(lead)) if lead else None,
            "lead_days_median": float(np.median(lead)) if lead else None,
        }
    return {
        "budget": budget,
        "orders": len(work),
        "late_orders": int(work.late.sum()),
        "first_day": daily[0]["day"],
        "last_day": daily[-1]["day"],
        "nonempty_days": len(daily),
        "average_precision": float(average_precision_score(work.late.astype(int), work.score)),
        "rule_average_precision": float(
            average_precision_score(work.late.astype(int), -work.days_to_promise)
        ),
        **measures,
        "daily": daily,
    }
