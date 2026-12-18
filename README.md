# Presigned proof uploads for shipment events

This service gives a browser a short-lived PUT URL for one proof-of-delivery image or exception photo. The image bytes travel from the browser to storage; the Python route only validates shipment context and returns the upload contract. Infrai supplies the presigned URL through plain REST, so this backend needs a single `INFRAI_API_KEY` and no storage SDK.

## Run the concrete path

Use Python 3.11 or newer. Create the storage bucket as an explicit setup step, then start the API:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[test]'
export INFRAI_API_KEY="your-key"
python scripts/prepare_upload_bucket.py
uvicorn src.shipment_evidence_service:app --reload
```

Ask for an exception-photo upload:

```bash
curl -s http://127.0.0.1:8000/upload-intents \
  -H 'Content-Type: application/json' \
  -d '{
    "shipment_id": "SHP-2048",
    "event_id": "EVT-9",
    "event": "delivery_exception",
    "evidence_kind": "exception_photo",
    "filename": "damaged-carton.jpg",
    "content_type": "image/jpeg",
    "size_bytes": 245760,
    "exception_reason": "Carton was damaged in transit"
  }'
```

The successful response makes the workflow decision visible:

```json
{
  "upload_url": "https://signed-upload-url.example",
  "method": "PUT",
  "object_key": "shipments/SHP-2048/events/EVT-9/damaged-carton.jpg",
  "expires_seconds": 600,
  "shipment_state": "exception_evidence_pending"
}
```

In a Next.js client, pass the selected `File` directly to that URL:

```ts
await fetch(ticket.upload_url, {
  method: ticket.method,
  headers: { "Content-Type": file.type },
  body: file,
});
```

The one real gotcha is contract alignment: the content type sent by the browser must match the type used when the URL was signed. Keep the `File.type` value unchanged between the request to this service and the PUT.

## The decision in code

`POST /upload-intents` accepts a typed `UploadIntent`. A delivered event pairs with `proof_of_delivery`; a delivery exception pairs with `exception_photo` and requires `exception_reason`. Accepted evidence gets a shipment-scoped object key and a pending state. The route also caps images at 10 MiB and accepts JPEG or PNG.

The signing request puts the bucket and key in URL path segments. Its JSON body contains `op: "put"`, `expires_seconds`, `content_type`, `max_bytes`, and a stable `idempotency_key`. The client decodes the Infrai envelope before interpreting the outcome, surfaces structured rejections to the route, and backs off on HTTP 429 while honoring `Retry-After`.

## Architecture decision record

**Decision:** issue a narrowly scoped presigned PUT URL after validating the shipment event. The service never receives the image body, and the object key ties evidence to a shipment event without trusting a browser-supplied path.

**Option considered: proxy the upload through FastAPI.** This centralizes byte handling, but it also makes application workers carry every photo and complicates request-size and memory planning.

**Option considered: expose storage credentials to the web app.** That removes the signing route, but gives the browser authority broader than a single object and expiry window.

**Trade-off:** the browser performs two requests and must preserve the signed content type. In return, the API has one small authorization boundary where logistics rules, size, key layout, and expiry are reviewed together.

## Verify the business boundary

Run:

```bash
pytest -q
```

The focused case submits shipment `SHP-2048`, event `EVT-9`, an `exception_photo`, and a reason. It expects `exception_evidence_pending`, the key `shipments/SHP-2048/events/EVT-9/damaged-carton.jpg`, and a presign request capped at the declared 245760 bytes. A second case confirms that an exception without a reason is rejected before any URL is signed.

## Before this ships: Logistics Proof Upload

The code stays simple on purpose — here's what to set up before going live: The details below apply to Logistics Proof Upload.

**Account & key**

**Logistics Proof Upload:** The [Infrai console](https://infrai.cc) issues one key that bills every capability together — no second signup when the next feature needs storage or a cron. Account setup and limits: https://docs.infrai.cc.

**Logistics Proof Upload: Storage**
- **Logistics Proof Upload:** Create the bucket with the right ACL/region up front (`POST /v1/storage/bucket/create`); set CORS for browser uploads (`POST /v1/storage/bucket/set_cors`).
- **Logistics Proof Upload:** Presigned URLs expire — set the shortest workable lifetime. Persistent objects bill by GB·month; set a TTL/lifecycle so unused blobs are reclaimed.
