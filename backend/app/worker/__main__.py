"""python -m app.worker runs until stopped. python -m app.worker --once runs the due jobs and exits."""

import argparse
import asyncio
import signal

from app.core.logging_config import configure_logging
from app.db.session import get_engine
from app.main import check_database_account
from app.worker.loop import drain, run_forever, schedule_daily_jobs


async def main(once: bool) -> None:
    await check_database_account()
    try:
        if once:
            await schedule_daily_jobs()
            await drain()
            return
        stop = asyncio.Event()
        for name in (signal.SIGINT, signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(name, stop.set)
        await run_forever(stop)
    finally:
        await get_engine().dispose()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true", help="run the due jobs and exit")
    configure_logging()
    asyncio.run(main(parser.parse_args().once))
