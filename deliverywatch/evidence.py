"""Run the same Phase 1 evidence workflow locally or in a Colab CPU runtime."""
import argparse
import json
import subprocess
from pathlib import Path

from sklearn.metrics import average_precision_score

from deliverywatch.artifacts import write_bundle
from deliverywatch.evaluation import replay
from deliverywatch.features import FEATURES, feature_frame, load_olist
from deliverywatch.training import SEED, finish_test, preprocessor, read_splits, select_model


def revision():
    try:
        return subprocess.check_output(["git", "rev-parse", "HEAD"], text=True,
                                       stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return "working-tree"


def flaml_benchmark(train, validation, budget):
    from flaml import AutoML

    transform = preprocessor().fit(feature_frame(train))
    x_train = transform.transform(feature_frame(train))
    x_val = transform.transform(feature_frame(validation))
    auto = AutoML()
    auto.fit(
        X_train=x_train, y_train=train.late.astype(int).to_numpy(),
        X_val=x_val, y_val=validation.late.astype(int).to_numpy(), task="classification",
        metric="ap", eval_method="holdout", retrain_full=False, auto_augment=False,
        time_budget=35, n_jobs=2, seed=SEED, estimator_list=["lrl2", "rf", "extra_tree"],
        verbose=0,
    )
    scores = auto.predict_proba(x_val)[:, 1]
    result = replay(validation, scores, budget)
    return {"estimator": auto.best_estimator, "budget_seconds": 35,
            "average_precision": float(average_precision_score(validation.late.astype(int), scores)),
            "late_caught": result["ml"]["late_caught"]}


def shap_plots(model, fit, showcase, output):
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import shap

    prep, classifier = model.steps[0][1], model.steps[1][1]
    background = prep.transform(feature_frame(fit.sample(min(40, len(fit)), random_state=SEED)))
    local_order = showcase.sort_values(["score", "approved_at", "order_id"],
                                       ascending=[False, True, True]).head(1)
    global_orders = showcase.sample(min(32, len(showcase)), random_state=SEED)
    explain = shap.Explainer(
        lambda matrix: classifier.predict_proba(matrix)[:, 1], background,
        feature_names=list(prep.get_feature_names_out()), algorithm="permutation", seed=SEED,
    )
    global_values = explain(prep.transform(feature_frame(global_orders)))
    local_values = explain(prep.transform(feature_frame(local_order)))
    shap.plots.beeswarm(global_values, max_display=12, show=False)
    plt.savefig(output / "shap_global.png", dpi=140, bbox_inches="tight")
    plt.close()
    shap.plots.waterfall(local_values[0], max_display=12, show=False)
    plt.savefig(output / "shap_local.png", dpi=140, bbox_inches="tight")
    plt.close()


def run(dataset, output, split_path=None, git_revision=None):
    split = read_splits(split_path) if split_path else read_splits()
    output = Path(output)
    output.mkdir(parents=True, exist_ok=True)
    frame, fingerprint = load_olist(dataset)
    winner, train, validation, validation_metrics, exclusions = select_model(frame, split)
    benchmark = flaml_benchmark(train, validation, split["daily_budget"])
    for name, part in [("train", train), ("validation", validation)]:
        part[[*FEATURES, "late"]].to_csv(output / f"orange_{name}.csv", index=False)
    model, fit, test, test_metrics, final_counts = finish_test(frame, split, winner)
    metrics = {
        "source": "olist", "dataset_fingerprint": fingerprint, "selected": winner, "splits": split,
        "eligibility_counts": frame.eligibility.value_counts().to_dict(),
        "all_outcomes": frame.outcome.value_counts().to_dict(),
        "conditional_outcome_counts": exclusions | final_counts,
        "validation": validation_metrics, "flaml_validation_only": benchmark, "test": test_metrics,
    }
    (output / "metrics.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    bundle = output / "deliverywatch-olist.zip"
    write_bundle(bundle, model, winner, fit, metrics, split, fingerprint,
                 git_revision or revision(), replay_frame=test)
    shap_plots(model, fit, test, output)
    print(json.dumps({
        "winner": winner, "test": {key: value for key, value in test_metrics.items() if key != "daily"},
        "bundle": str(bundle),
    }, indent=2))
    return metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", help="Olist ZIP or directory holding the three required CSV files")
    parser.add_argument("--output", default="artifacts/evidence")
    parser.add_argument("--splits")
    parser.add_argument("--git-revision")
    args = parser.parse_args()
    run(args.dataset, args.output, args.splits, args.git_revision)


if __name__ == "__main__":
    main()
