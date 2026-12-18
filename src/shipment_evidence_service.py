from enum import StrEnum
from hashlib import sha256
from typing import Annotated, Any

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel, Field

from src.infrai_storage import InfraiError, InfraiStorage

BUCKET = "logistics-proof-files"
MAX_PROOF_BYTES = 10 * 1024 * 1024


class ShipmentEvent(StrEnum):
    DELIVERED = "delivered"
    DELIVERY_EXCEPTION = "delivery_exception"


class EvidenceKind(StrEnum):
    PROOF_OF_DELIVERY = "proof_of_delivery"
    EXCEPTION_PHOTO = "exception_photo"


class UploadIntent(BaseModel):
    shipment_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9-]{3,64}$")]
    event_id: Annotated[str, Field(pattern=r"^[A-Za-z0-9-]{3,64}$")]
    event: ShipmentEvent
    evidence_kind: EvidenceKind
    filename: Annotated[str, Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")]
    content_type: Annotated[str, Field(pattern=r"^image/(jpeg|png)$")]
    size_bytes: Annotated[int, Field(gt=0, le=MAX_PROOF_BYTES)]
    exception_reason: Annotated[str | None, Field(min_length=3, max_length=240)] = None


class UploadTicket(BaseModel):
    upload_url: str
    method: str
    object_key: str
    expires_seconds: int
    shipment_state: str


def storage_client() -> InfraiStorage:
    return InfraiStorage()


def decide_object_key(intent: UploadIntent) -> tuple[str, str]:
    if intent.event is ShipmentEvent.DELIVERED:
        if intent.evidence_kind is not EvidenceKind.PROOF_OF_DELIVERY:
            raise ValueError("a delivered event accepts proof_of_delivery evidence")
        state = "delivery_evidence_pending"
    else:
        if intent.evidence_kind is not EvidenceKind.EXCEPTION_PHOTO:
            raise ValueError("a delivery_exception accepts exception_photo evidence")
        if intent.exception_reason is None:
            raise ValueError("exception_reason is required for a delivery_exception")
        state = "exception_evidence_pending"

    key = f"shipments/{intent.shipment_id}/events/{intent.event_id}/{intent.filename}"
    return key, state


app = FastAPI(title="Shipment evidence upload service")


@app.post("/upload-intents", response_model=UploadTicket)
async def create_upload_intent(
    intent: UploadIntent,
    storage: Annotated[InfraiStorage, Depends(storage_client)],
) -> UploadTicket:
    try:
        object_key, shipment_state = decide_object_key(intent)
    except ValueError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error

    request_identity = sha256(
        f"{intent.shipment_id}:{intent.event_id}:{intent.filename}".encode()
    ).hexdigest()
    try:
        signed: dict[str, Any] = await storage.presign_put(
            bucket=BUCKET,
            key=object_key,
            content_type=intent.content_type,
            max_bytes=intent.size_bytes,
            idempotency_key=request_identity,
        )
    except InfraiError as error:
        caller_status = error.status_code if 400 <= error.status_code < 500 else 502
        raise HTTPException(
            status_code=caller_status,
            detail={"code": error.code, "message": str(error.detail.get("message", "request rejected"))},
        ) from error

    return UploadTicket(
        upload_url=str(signed["url"]),
        method="PUT",
        object_key=object_key,
        expires_seconds=600,
        shipment_state=shipment_state,
    )

