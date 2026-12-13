import asyncio
import logging
import os
import sys
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

SEOUL = ZoneInfo("Asia/Seoul")
SCRIPT = Path(__file__).resolve().parents[1] / "scripts/sync_deposits.py"
logger = logging.getLogger("uvicorn.error")


def next_run(now):
    target = now.astimezone(SEOUL).replace(hour=2, minute=0, second=0, microsecond=0)
    return target if target > now else target + timedelta(days=1)


async def schedule():
    while True:
        now = datetime.now(SEOUL)
        await asyncio.sleep((next_run(now) - now).total_seconds())
        try:
            process = await asyncio.create_subprocess_exec(sys.executable, str(SCRIPT), "--apply")
            try:
                if await process.wait():
                    logger.error("BNK PDF synchronization failed")
            except asyncio.CancelledError:
                if process.returncode is None:
                    process.terminate()
                    await process.wait()
                raise
        except OSError:
            logger.exception("Unable to run BNK PDF synchronization")


@asynccontextmanager
async def lifespan(app):
    if os.getenv("BNK_SYNC_ENABLED", "true").lower() != "true":
        yield
        return
    task = asyncio.create_task(schedule())
    try:
        yield
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
