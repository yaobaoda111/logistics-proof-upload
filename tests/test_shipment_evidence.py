from fastapi.testclient import TestClient

from src.shipment_evidence_service import app, storage_client


class RecordingStorage:
    def __init__(self) -> None:
        self.calls: list[dict[str, object]] = []

    async def presign_put(self, **request: object) -> dict[str, str]:
        self.calls.append(request)
        return {"url": "https://uploads.example/signed-proof"}


def test_exception_photo_moves_shipment_to_pending_evidence() -> None:
    storage = RecordingStorage()
    app.dependency_overrides[storage_client] = lambda: storage
    try:
        response = TestClient(app).post(
            "/upload-intents",
            json={
                "shipment_id": "SHP-2048",
                "event_id": "EVT-9",
                "event": "delivery_exception",
                "evidence_kind": "exception_photo",
                "filename": "damaged-carton.jpg",
                "content_type": "image/jpeg",
                "size_bytes": 245760,
                "exception_reason": "Carton was damaged in transit",
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == {
        "upload_url": "https://uploads.example/signed-proof",
        "method": "PUT",
        "object_key": "shipments/SHP-2048/events/EVT-9/damaged-carton.jpg",
        "expires_seconds": 600,
        "shipment_state": "exception_evidence_pending",
    }
    assert storage.calls[0]["content_type"] == "image/jpeg"
    assert storage.calls[0]["max_bytes"] == 245760


def test_exception_event_requires_a_reason_before_signing() -> None:
    storage = RecordingStorage()
    app.dependency_overrides[storage_client] = lambda: storage
    try:
        response = TestClient(app).post(
            "/upload-intents",
            json={
                "shipment_id": "SHP-2048",
                "event_id": "EVT-10",
                "event": "delivery_exception",
                "evidence_kind": "exception_photo",
                "filename": "doorstep.png",
                "content_type": "image/png",
                "size_bytes": 4096,
            },
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert storage.calls == []

