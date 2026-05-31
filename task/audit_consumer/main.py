import os
import json
import asyncio
import signal
from collections import deque
from datetime import datetime, timezone, timedelta
from contextlib import asynccontextmanager
from fastapi import FastAPI
import redis.asyncio as aioredis
import aiofiles

AUDIT_LOG_PATH = "/app/logs/audit.log"
stop_event = asyncio.Event()

# In-memory буфер для быстрого чтения. Ограничен, чтобы не потреблять всю память.
recent_events = deque(maxlen=10_000)


def _handle_signal():
    stop_event.set()


async def audit_worker(redis_client: aioredis.Redis):
    """Фоновый цикл: забирает события из Redis и пишет в файл/буфер"""
    print("[Audit] Worker started.")
    while not stop_event.is_set():
        try:
            # BRPOP с таймаутом 1 сек. Возвращает None, если очередь пуста.
            res = await redis_client.brpop("queue:audit_events", timeout=1.0)
            if res is None:
                continue

            _, raw = res
            event = json.loads(raw)
            event["received_at"] = datetime.now(timezone.utc).isoformat()

            # 1. Сохраняем в RAM-буфер
            recent_events.append(event)

            # 2. Асинхронно пишем в файл
            async with aiofiles.open(AUDIT_LOG_PATH, mode="a", encoding="utf-8") as f:
                await f.write(json.dumps(event, ensure_ascii=False) + "\n")

        except asyncio.CancelledError:
            break
        except Exception as e:
            print(f"[Audit] Error processing event: {e}")
            await asyncio.sleep(0.5)

    print("[Audit] Worker stopped.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Инициализация Redis
    app.state.redis = aioredis.from_url(
        os.getenv("REDIS_URL", "redis://redis:6379"),
        decode_responses=True,
        retry_on_timeout=True
    )
    await app.state.redis.ping()
    print("[Audit] Connected to Redis.")

    # Регистрация обработчиков сигналов для graceful shutdown
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, _handle_signal)

    # Запуск фоновой задачи
    app.state.worker_task = asyncio.create_task(audit_worker(app.state.redis))
    yield

    # Graceful shutdown
    print("[Audit] Shutting down...")
    stop_event.set()
    app.state.worker_task.cancel()
    try:
        await app.state.worker_task
    except asyncio.CancelledError:
        pass
    await app.state.redis.aclose()
    print("[Audit] Shutdown complete.")


app = FastAPI(lifespan=lifespan, title="Audit Consumer")


@app.get("/history")
async def get_history():
    """Возвращает последние 100 записей аудита"""
    return list(recent_events)[-100:]


@app.get("/stats")
async def get_stats():
    """Возвращает агрегированную статистику"""
    now = datetime.now(timezone.utc)
    one_hour_ago = now - timedelta(hours=1)
    last_hour_count = 0
    unique_prefixes = set()

    for evt in recent_events:
        unique_prefixes.add(evt.get("prefix"))
        ts_str = evt.get("timestamp") or evt.get("received_at")
        if ts_str:
            try:
                ts = datetime.fromisoformat(ts_str)
                if ts.tzinfo is None:
                    ts = ts.replace(tzinfo=timezone.utc)
                if ts >= one_hour_ago:
                    last_hour_count += 1
            except ValueError:
                pass

    return {
        "total_checks": len(recent_events),
        "unique_prefixes": len(unique_prefixes),
        "last_hour_checks": last_hour_count
    }