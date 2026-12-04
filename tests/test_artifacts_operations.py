import json
from zipfile import ZipFile

import pytest

from deliverywatch.artifacts import read_bundle, write_bundle
from deliverywatch.operations import change_champion, drift_report, gate_candidate
from deliverywatch.training import fit_model


def test_trusted_bundle_verifies_pipeline_example_checksum_and_versions(tmp_path, train_frame):
    destination = tmp_path / "evidence.zip"
    model = fit_model("logistic", train_frame)
    manifest = write_bundle(destination, model, "logistic", train_frame, {}, {}, "a" * 64, "test")
    with pytest.raises(ValueError, match="trusted"):
        read_bundle(destination)
    assert read_bundle(destination, trusted=True)["manifest"] == manifest
    with ZipFile(destination) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    edited = json.loads(files["manifest.json"])
    edited["example"]["expected_score"] = 2
    files["manifest.json"] = json.dumps(edited)
    with ZipFile(destination, "w") as archive:
        for name, payload in files.items():
            archive.writestr(name, payload)
    with pytest.raises(ValueError, match="Example score"):
        read_bundle(destination, trusted=True)
    files["manifest.json"] = json.dumps(manifest)
    files["metrics.json"] = "{} corrupted"
    with ZipFile(destination, "w") as archive:
        for name, payload in files.items():
            archive.writestr(name, payload)
    with pytest.raises(ValueError, match="Checksum mismatch"):
        read_bundle(destination, trusted=True)


class MemoryRegistry:
    alias = "1"

    def champion(self):
        return self.alias

    def set_champion(self, version):
        self.alias = version


def test_promotion_and_rollback_require_matching_fastapi_serving_scores():
    registry = MemoryRegistry()
    example = {"input": {}, "expected_score": .31}
    assert change_champion(registry, "2", "1", example, lambda *_: [.25]).startswith("kept:")
    assert registry.alias == "1"

    def broken(*_):
        raise TimeoutError

    assert "serving check failed" in change_champion(registry, "2", "1", example, broken)
    assert registry.alias == "1"
    assert change_champion(registry, "2", "1", example, lambda *_: [.31]) == "champion set to 2"
    assert registry.alias == "2"
    assert "champion changed" in change_champion(registry, "3", "1", example, lambda *_: [.31])
    assert change_champion(registry, "1", "2", example, lambda *_: [.31]) == "champion set to 1"
    assert registry.alias == "1"


def test_metrics_gate_cannot_trade_away_late_orders():
    incumbent = {"average_precision": .30, "ml": {"late_caught": 21}}
    assert "fewer" in gate_candidate(incumbent, {"average_precision": .40, "ml": {"late_caught": 20}}, .005)
    assert "average precision" in gate_candidate(
        incumbent, {"average_precision": .304, "ml": {"late_caught": 22}}, .005,
    )
    assert gate_candidate(incumbent, {"average_precision": .31, "ml": {"late_caught": 21}}, .005) is None


def test_drift_detects_movement_and_missingness(train_frame):
    from deliverywatch.artifacts import reference_profile

    baseline = reference_profile(train_frame)
    assert all(item["distance"] == 0 for item in drift_report(train_frame, baseline).values())
    shifted = train_frame.assign(freight_value=100, customer_state=None)
    report = drift_report(shifted, baseline)
    assert report["freight_value"]["distance"] > .5
    assert report["customer_state"]["missing_increase"] == 1
