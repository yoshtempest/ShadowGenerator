from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from tests.conftest import FakeEngine


def test_websocket_receives_generation_lifecycle(settings: Settings) -> None:
    engine = FakeEngine()
    app = create_app(settings, engine=engine)
    with TestClient(app) as client, client.websocket_connect("/ws") as websocket:
        hello = websocket.receive_json()
        assert hello["type"] == "hello"

        response = client.post(
            "/api/generations",
            json={
                "prompt": "teste via websocket",
                "width": 512,
                "height": 512,
                "steps": 2,
                "seed": 5,
            },
        )
        assert response.status_code == 202
        generation_id = response.json()["id"]

        seen: list[str] = []
        completed = None
        for _ in range(100):
            event = websocket.receive_json()
            seen.append(event["type"])
            if (
                event["type"] == "generation.updated"
                and event["data"]["generation"]["id"] == generation_id
                and event["data"]["generation"]["status"] == "completed"
            ):
                completed = event["data"]["generation"]
                break
        assert completed is not None
        assert len(completed["images"]) == 1
        assert "generation.created" in seen
        assert "generation.progress" in seen
        assert "image.created" in seen
        assert "queue.updated" in seen

        image_id = completed["images"][0]["id"]
        delete_response = client.delete(f"/api/images/{image_id}")
        assert delete_response.status_code == 204
        deleted_types: list[str] = []
        for _ in range(20):
            event = websocket.receive_json()
            deleted_types.append(event["type"])
            if event["type"] == "generation.deleted":
                break
        assert "image.deleted" in deleted_types
        assert "generation.deleted" in deleted_types
