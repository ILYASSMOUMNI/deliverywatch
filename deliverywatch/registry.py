"""MLflow registration and a common version-loading path for API and Prefect."""
import os
from functools import cached_property, lru_cache
from pathlib import Path
from tempfile import TemporaryDirectory

from deliverywatch.artifacts import SCHEMA, versions
from deliverywatch.features import feature_frame
from deliverywatch.training import probabilities

MODEL_NAME = "deliverywatch-late-delivery"
ALIAS = "champion"


class Registry:
    def __init__(self, uri=None):
        self.uri = uri or os.getenv("MLFLOW_TRACKING_URI", "http://127.0.0.1:5000")

    @cached_property
    def client(self):
        from mlflow import MlflowClient

        return MlflowClient(tracking_uri=self.uri, registry_uri=self.uri)

    def champion(self):
        from mlflow.exceptions import MlflowException

        try:
            return self.client.get_model_version_by_alias(MODEL_NAME, ALIAS).version
        except MlflowException as error:
            if error.error_code == "RESOURCE_DOES_NOT_EXIST" or (
                error.error_code == "INVALID_PARAMETER_VALUE" and "alias" in str(error).lower()
            ):
                return None
            raise

    @lru_cache(maxsize=4)
    def load(self, version):
        import mlflow

        mlflow.set_tracking_uri(self.uri)
        mlflow.set_registry_uri(self.uri)
        return mlflow.sklearn.load_model(f"models:/{MODEL_NAME}/{version}")

    def version(self, version):
        return self.client.get_model_version(MODEL_NAME, version)

    def set_champion(self, version):
        self.client.set_registered_model_alias(MODEL_NAME, ALIAS, str(version))

    def register(self, model, manifest, metrics, profile, stage):
        import mlflow

        mlflow.set_tracking_uri(self.uri)
        mlflow.set_registry_uri(self.uri)
        mlflow.set_experiment("DeliveryWatch")
        tags = {key: str(manifest[key]) for key in ("dataset_fingerprint", "git_revision", "model_name")}
        tags.update(stage=stage, source=manifest.get("source", "olist"))
        with mlflow.start_run(run_name=stage, tags=tags) as run:
            mlflow.log_dict(manifest, "manifest.json")
            mlflow.log_dict(metrics, "metrics.json")
            mlflow.log_dict(profile, "reference.json")
            flat_metrics = {key: value for key, value in metrics.items()
                            if isinstance(value, (int, float)) and not isinstance(value, bool)}
            if "test" in metrics:
                test = metrics["test"]
                flat_metrics.update(
                    test_average_precision=test["average_precision"],
                    test_ml_late_caught=test["ml"]["late_caught"],
                    test_rule_late_caught=test["rule"]["late_caught"],
                )
            mlflow.log_metrics(flat_metrics)
            example = feature_frame([manifest["example"]["input"]])
            signature = mlflow.models.infer_signature(feature_frame([{
                **{column: 1.0 for column, kind in SCHEMA.items() if kind.startswith("number")},
                "customer_state": "SP",
            }]), probabilities(model, example))
            mlflow.sklearn.log_model(
                model, "pipeline", signature=signature, input_example=example,
                pip_requirements=[f"{name}=={version}" for name, version in versions().items()],
            )
            version = mlflow.register_model(f"runs:/{run.info.run_id}/pipeline", MODEL_NAME).version
        for key, value in tags.items():
            self.client.set_model_version_tag(MODEL_NAME, version, key, value)
        return version

    def read_artifact(self, version, filename):
        import json

        with TemporaryDirectory() as directory:
            path = self.client.download_artifacts(self.version(version).run_id, filename, directory)
            return json.loads(Path(path).read_text(encoding="utf-8"))
