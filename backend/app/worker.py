"""Background jobs, with TaskIQ.

Work that shouldn't hold up a response (sending email now; reminders and statement reading later) is a
*task*: a function in a feature's `tasks.py`, decorated with `@broker.task(task_name=...)`, queued from a
route or service with `enqueue(task, ...)`.

Where tasks run depends on REDIS_URL:

- **Not set** (local, the free Render deploy): an in-process broker. `enqueue` hands the task to the web
  server's event loop and returns at once; the task runs in a thread right after. No Redis, no second process.
- **Set**: tasks go onto a Redis list and a separate worker process runs them, with retries:
      taskiq worker app.worker:broker
  Scale that process separately from the API. Every task module is imported at the bottom of this file, so
  the worker finds them all without a filesystem search.

Rules for tasks (the same as in any queue):
- Arguments cross Redis as JSON: pass ids and strings, never ORM objects or sessions. Re-read what you need.
- A retried task runs more than once, so it must be safe to repeat.
- A task that needs the database opens its own session (`with SessionLocal() as db:`) and commits itself.
- Always give an explicit `task_name`: queued jobs are found by name, so a moved function keeps working.
"""

import asyncio
from functools import partial

import anyio.from_thread
from taskiq import AsyncBroker, AsyncTaskiqDecoratedTask, InMemoryBroker, SimpleRetryMiddleware

from app.core.config import settings

TESTING = settings.APP_ENV == "test"  # set by tests/conftest.py

broker: AsyncBroker
if settings.REDIS_URL and not TESTING:
    from taskiq_redis import ListQueueBroker, RedisAsyncResultBackend

    broker = ListQueueBroker(url=settings.REDIS_URL, queue_name=f"bahi-{settings.APP_ENV}").with_result_backend(
        RedisAsyncResultBackend(redis_url=settings.REDIS_URL, result_ex_time=3600)
    )
    broker.add_middlewares(SimpleRetryMiddleware(default_retry_count=3))
else:
    # Under tests a task runs to completion before `enqueue` returns, so tests can check what it did.
    broker = InMemoryBroker(await_inplace=TESTING)


def enqueue(task: AsyncTaskiqDecoratedTask, /, *args, **kwargs) -> None:
    """Queue a task from ordinary (sync) code: routes and services run in worker threads, not the event loop."""
    try:
        anyio.from_thread.run(partial(task.kiq, *args, **kwargs))
    except RuntimeError:
        # Not inside the web server (a script, a shell): run it on a loop of our own.
        asyncio.run(task.kiq(*args, **kwargs))


async def start() -> None:
    """Called by the web app on startup, so it can queue tasks. The worker process starts the broker itself."""
    if not broker.is_worker_process:
        await broker.startup()


async def stop() -> None:
    if not broker.is_worker_process:
        await broker.shutdown()


# Every task module, so the worker process registers them all. Imported last: they import `broker` above.
from app.routers.auth import tasks as _auth_tasks  # noqa: E402, F401
