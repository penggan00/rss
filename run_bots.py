import asyncio
import signal
from typing import List, Optional, Sequence, Tuple

from telegram.ext import Application

import gpt
import qq


async def run_applications(
    applications: List[Tuple[Application, Optional[Sequence[str]], int]]
) -> None:
    loop = asyncio.get_running_loop()
    stop_event = asyncio.Event()

    for signum in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(signum, stop_event.set)

    initialized = []
    started = []
    polling = []

    try:
        for application, _, _ in applications:
            await application.initialize()
            initialized.append(application)
            if application.post_init:
                await application.post_init(application)

        for application, allowed_updates, timeout in applications:
            if application.updater is None:
                raise RuntimeError("Telegram Application has no Updater")
            await application.updater.start_polling(
                allowed_updates=allowed_updates,
                timeout=timeout,
            )
            polling.append(application)

        for application, _, _ in applications:
            await application.start()
            started.append(application)

        print("GPT and QQ Telegram bots are running.")
        await stop_event.wait()
    finally:
        for application in reversed(polling):
            await application.updater.stop()

        for application in reversed(started):
            if application.post_stop:
                await application.post_stop(application)
            await application.stop()

        for application in reversed(initialized):
            if application.post_shutdown:
                await application.post_shutdown(application)
            await application.shutdown()


def main() -> None:
    if not gpt.validate_config():
        raise SystemExit(1)

    applications = [
        (
            gpt.create_application(),
            ["message", "callback_query"],
            gpt.POLLING_TIMEOUT,
        ),
        (qq.create_application(), None, 10),
    ]
    asyncio.run(run_applications(applications))


if __name__ == "__main__":
    main()
