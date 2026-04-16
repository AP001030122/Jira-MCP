from __future__ import annotations

import asyncio
import logging


logger = logging.getLogger("jira_mcp.worker.bulk_update")


async def run_bulk_update_job() -> None:
    logger.info("bulk_update_worker_started")
    await asyncio.sleep(0)


if __name__ == "__main__":
    asyncio.run(run_bulk_update_job())

