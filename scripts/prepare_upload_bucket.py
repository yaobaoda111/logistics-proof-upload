import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.infrai_storage import InfraiStorage
from src.shipment_evidence_service import BUCKET


async def main() -> None:
    result = await InfraiStorage().create_bucket(BUCKET)
    print({"bucket": result.get("name", BUCKET), "ready": True})


if __name__ == "__main__":
    asyncio.run(main())

