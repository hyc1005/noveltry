from __future__ import annotations

from fastapi.testclient import TestClient

from novel_engine.project import Project
from novel_engine.web.app import create_app


def test_bootstrap_and_local_token(project: Project) -> None:
    client = TestClient(create_app(project.root), base_url="http://127.0.0.1")
    response = client.get("/api/bootstrap")
    assert response.status_code == 200
    payload = response.json()
    assert payload["name"] == "Noveltry"
    assert payload["project"]["title"] == "测试小说"
    assert payload["csrf_token"]
    assert payload["actions"]


def test_post_requires_local_token(project: Project) -> None:
    client = TestClient(create_app(project.root), base_url="http://127.0.0.1")
    response = client.post(
        "/api/actions/project.status",
        json={"action_id": "project.status", "args": {}},
    )
    assert response.status_code == 403


def test_action_api_and_confirmation(project: Project) -> None:
    client = TestClient(create_app(project.root), base_url="http://127.0.0.1")
    token = client.get("/api/bootstrap").json()["csrf_token"]
    headers = {"X-Noveltry-Token": token}
    status = client.post(
        "/api/actions/project.status",
        headers=headers,
        json={"action_id": "project.status", "args": {}},
    )
    assert status.status_code == 200
    assert status.json()["ok"] is True

    body = {
        "action_id": "canon.update",
        "args": {"name": "author_intent", "content": "API 作者意图"},
    }
    first = client.post("/api/actions/canon.update", headers=headers, json=body)
    assert first.json()["status"] == "needs_confirmation"
    body["confirmation_token"] = first.json()["confirmation_token"]
    second = client.post("/api/actions/canon.update", headers=headers, json=body)
    assert second.json()["status"] == "completed"
    assert (project.root / "canon" / "author_intent.md").read_text(encoding="utf-8") == "API 作者意图\n"


def test_non_local_host_is_rejected(project: Project) -> None:
    client = TestClient(create_app(project.root), base_url="http://example.com")
    response = client.get("/api/bootstrap")
    assert response.status_code == 403
