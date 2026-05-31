import os
import asyncio
import signal
import json
from collections import defaultdict
import redis.asyncio as aioredis

stop_event = asyncio.Event()

def _handle_signal():
    """Устанавливаем флаг остановки при SIGTERM/SIGINT"""
    stop_event.set()

def load_hashes(filepath: str) -> dict:
    """Загружает breached_hashes.txt в память: {prefix: [(suffix, count), ...]}"""
    print(f"[Worker] Loading hashes from {filepath}...")
    db = defaultdict(list)
    with open(filepath, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            sha1_hash, count_str = line.split(":")
            db[sha1_hash[:5]].append((sha1_hash[5:], int(count_str)))

    total_hashes = sum(len(v) for v in db.values())
    print(f"[Worker] Loaded {total_hashes} hashes grouped into {len(db)} prefixes.")
    return dict(db)

async def main():
    # 1. Обработка сигналов для graceful shutdown
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, _handle_signal)

    # 2. Подключение к Redis
    redis_client = aioredis.from_url(
        os.getenv("REDIS_URL", "redis://redis:6379"),
        decode_responses=True,
        retry_on_timeout=True
    )
    await redis_client.ping()
    print("[Worker] Connected to Redis.")

    # 3. Загрузка базы утечек в память
    db = load_hashes("/data/breached_hashes.txt")

    # 4. Основной цикл обработки
    print("[Worker] Listening for lookup requests...")
    while not stop_event.is_set():
        try:
            # BRPOP возвращает None при таймауте, а не выбрасывает исключение
            result = await redis_client.brpop("queue:lookup_requests", timeout=1.0)
            if result is None:
                continue

            _, raw_msg = result
            msg = json.loads(raw_msg)
            request_id = msg["request_id"]
            prefix = msg["prefix"]

            # Поиск совпадений
            matches = []
            if prefix in db:
                matches = [{"suffix": suffix, "count": count} for suffix, count in db[prefix]]

            # Отправка ответа в персональную очередь gateway
            response_payload = json.dumps({"matches": matches})
            await redis_client.lpush(f"queue:lookup_responses:{request_id}", response_payload)

        except Exception as e:
            print(f"[Worker] Error processing message: {e}")
            await asyncio.sleep(0.1)

    # 5. Graceful shutdown
    print("[Worker] Shutting down gracefully...")
    await redis_client.aclose()

if __name__ == "__main__":
    asyncio.run(main())