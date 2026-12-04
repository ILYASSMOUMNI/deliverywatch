from fastapi.testclient import TestClient
import pytest

from deliverywatch.api import create_app
from deliverywatch.db import Score, session_factory
from deliverywatch.training import fit_model


class MissingRegistry:
    def champion(self):
        return None


def auth(client, name, password):
    response = client.post("/api/login", json={
        "email": f"{name}@deliverywatch.test", "password": password,
    })
    assert response.status_code == 200
    return {"Authorization": "Bearer " + response.json()["token"]}


def test_staff_quick_login_is_limited_to_the_default_demo(monkeypatch):
    monkeypatch.delenv("DEMO_STAFF_PASSWORD", raising=False)
    sessions = session_factory("sqlite://")
    credentials = {"email": "test", "password": "test"}
    with TestClient(create_app(sessions, MissingRegistry(), seed=True)) as client:
        response = client.post("/api/login", json=credentials)
        assert response.status_code == 200
        assert response.json()["role"] == "staff"
        headers = {"Authorization": "Bearer " + response.json()["token"]}
        assert client.get("/api/staff/days", headers=headers).status_code == 200
        assert client.post("/api/login", json=credentials | {"password": "wrong"}).status_code == 401

    with TestClient(create_app(sessions, MissingRegistry(), seed=False)) as client:
        assert client.post("/api/login", json=credentials).status_code == 401

    monkeypatch.setenv("DEMO_STAFF_PASSWORD", "custom-staff-password")
    with TestClient(create_app(sessions, MissingRegistry(), seed=True)) as client:
        assert client.post("/api/login", json=credentials).status_code == 401
        assert client.post(
            "/api/login", json=credentials | {"email": "test@deliverywatch.test"}
        ).status_code == 401


def test_android_quick_login_uses_mayas_customer_account(monkeypatch):
    monkeypatch.delenv("DEMO_CUSTOMER_PASSWORD", raising=False)
    sessions = session_factory("sqlite://")
    credentials = {"email": "test", "password": "test", "portal": "customer"}
    with TestClient(create_app(sessions, MissingRegistry(), seed=True)) as client:
        response = client.post("/api/login", json=credentials)
        assert response.status_code == 200
        session = response.json()
        assert session["role"] == "customer"
        assert session["email"] == "maya@deliverywatch.test"
        headers = {"Authorization": "Bearer " + session["token"]}
        assert client.get("/api/customer/orders/FIX-1200", headers=headers).status_code == 200
        assert client.get("/api/customer/orders/FIX-1201", headers=headers).status_code == 404
        assert client.get("/api/staff/days", headers=headers).status_code == 403
        assert client.post("/api/login", json=credentials | {"password": "wrong"}).status_code == 401

    with TestClient(create_app(sessions, MissingRegistry(), seed=False)) as client:
        assert client.post("/api/login", json=credentials).status_code == 401

    monkeypatch.setenv("DEMO_CUSTOMER_PASSWORD", "custom-customer-password")
    with TestClient(create_app(sessions, MissingRegistry(), seed=True)) as client:
        assert client.post("/api/login", json=credentials).status_code == 401


def test_customer_isolation_staff_actions_and_receipt():
    app = create_app(session_factory("sqlite://"), MissingRegistry(), seed=True)
    with TestClient(app) as client:
        assert client.get("/api/customer/orders").status_code == 401
        staff = auth(client, "staff", "staff-demo-2026")
        maya = auth(client, "maya", "customer-demo-2026")
        noah = auth(client, "noah", "customer-demo-2026")
        assert client.get("/api/staff/days", headers=maya).status_code == 403
        assert client.get("/api/customer/orders", headers=staff).status_code == 403
        url = "/api/customer/orders/FIX-1200"
        assert client.get(url, headers=noah).status_code == 404
        assert client.post(url + "/receipt", headers=noah).status_code == 404
        ids = {row["order_id"] for row in client.get("/api/customer/orders", headers=noah).json()}
        assert ids == {"FIX-1201"}
        base = "/api/staff/orders/FIX-1200"
        assert client.post(base + "/review", headers=staff, json={"message": "Private note"}).status_code == 201
        assert client.post(base + "/update", headers=maya, json={"message": "Wrong role"}).status_code == 403
        assert client.post(base + "/update", headers=staff, json={"message": "Delivery checked"}).status_code == 201
        timeline = client.get(url, headers=maya).json()
        assert "Private note" not in str(timeline)
        assert "Delivery checked" in str(timeline)
        assert not {"score", "model_version", "explanation"} & timeline.keys()
        assert all("model_version" not in event for event in timeline["timeline"])
        for _ in range(2):
            result = client.post(url + "/receipt", headers=maya).json()
        assert result["status"] == "Receipt confirmed"
        assert sum(event["kind"] == "receipt" for event in result["timeline"]) == 1


def test_unscored_queue_does_not_invent_probabilities():
    app = create_app(session_factory("sqlite://"), MissingRegistry(), seed=True)
    with TestClient(app) as client:
        staff = auth(client, "staff", "staff-demo-2026")
        queue = client.get("/api/staff/queue?day=2026-07-10&budget=5&reveal=true", headers=staff).json()
        assert not queue["model_available"]
        assert queue["ml"]["orders"] == []
        assert len(queue["rule"]["orders"]) == 5
        assert all(item["score"] is None for item in queue["rule"]["orders"])


def test_serving_persists_version_features_and_timestamp(train_frame):
    model = fit_model("logistic", train_frame)

    class Registry:
        def champion(self):
            return "7"

        def load(self, version):
            assert version == "7"
            return model

    sessions = session_factory("sqlite://")
    app = create_app(sessions, Registry(), secret="deliverywatch-registry-testing-key", seed=True)
    with TestClient(app) as client:
        staff = auth(client, "staff", "staff-demo-2026")
        path = "/api/staff/queue?day=2026-07-10&budget=5"
        queue = client.get(path, headers=staff).json()
        assert queue["model_available"]
        assert len(queue["ml"]["orders"]) == len(queue["rule"]["orders"]) == 5
        assert queue["ml"]["orders"][0]["model_version"] == "7"
        assert client.get(path, headers=staff).status_code == 200
        with sessions() as db:
            assert db.query(Score).count() == 36
            row = db.query(Score).first()
            example = row.feature_snapshot
            expected = row.probability
            assert row.scored_at is not None
        probe = {"version": "7", "inputs": [example]}
        assert client.post("/internal/model-probe", json=probe).status_code == 403
        headers = {"X-Service-Token": "deliverywatch-registry-testing-key"}
        assert client.post("/internal/model-probe", headers=headers, json=probe).json()["scores"] == pytest.approx(
            [expected]
        )
        probe["inputs"][0]["late"] = 1
        assert client.post("/internal/model-probe", headers=headers, json=probe).status_code == 422
