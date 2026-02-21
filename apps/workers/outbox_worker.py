from __future__ import annotations

import asyncio
import json
import os
from typing import Any

from aiokafka import AIOKafkaProducer

from apps.shared.config import CONFIG
from apps.shared.event_store import fetch_unpublished, get_engine, mark_published


async def publish_outbox() -> None:
    CONFIG.kafka_bootstrap = os.getenv("KAFKA_BOOTSTRAP", CONFIG.kafka_bootstrap)
    CONFIG.event_store_dsn = os.getenv("EVENT_STORE_DSN", CONFIG.event_store_dsn)
    producer = AIOKafkaProducer(bootstrap_servers=CONFIG.kafka_bootstrap)
    await producer.start()
    try:
        while True:
            batch = fetch_unpublished(get_engine(), limit=50)
            if not batch:
                await asyncio.sleep(0.5)
                continue
            ids = []
            for row in batch:
                await producer.send_and_wait(
                    row["topic"], json.dumps(row["payload"]).encode("utf-8")
                )
                ids.append(row["id"])
            mark_published(get_engine(), ids)
    finally:
        await producer.stop()


def main() -> None:
    asyncio.run(publish_outbox())


if __name__ == "__main__":
    main()
