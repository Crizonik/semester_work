import asyncio
import aiohttp
import time
import statistics
import hashlib


# Локальная функция хеширования
def hash_password_locally(password: str) -> tuple[str, str]:
    sha1_hash = hashlib.sha1(password.encode("utf-8")).hexdigest().upper()
    return sha1_hash[:5], sha1_hash[5:]


async def send_request(session: aiohttp.ClientSession, password: str) -> dict:
    start = time.perf_counter()

    # 1. Хешируем локально
    prefix, suffix = hash_password_locally(password)

    try:
        # 2. Отправляем ТОЛЬКО префикс на сервер
        async with session.post(
                "http://localhost:8080/check",
                json={"prefix": prefix},
                headers={"Content-Type": "application/json"},
                timeout=aiohttp.ClientTimeout(total=10)
        ) as resp:
            result = await resp.json()

            # 3. Проверяем результат ЛОКАЛЬНО
            matches = result.get("matches", [])
            # Ищем, есть ли наш suffix в списке, который прислал сервер
            is_breached = any(m["suffix"] == suffix for m in matches)

            return {
                "breached": is_breached,
                "latency": (time.perf_counter() - start) * 1000
            }

    except Exception as e:
        return {"breached": False, "latency": (time.perf_counter() - start) * 1000}


async def run_load_test(num_requests: int = 1000, concurrency: int = 50):
    print(f"Запуск теста: {num_requests} запросов")

    passwords = ["123456", "password", "qwerty", "admin", "letmein"] * (num_requests // 5)
    latencies = []
    start_time = time.perf_counter()

    async with aiohttp.ClientSession() as session:
        tasks = [send_request(session, pwd) for pwd in passwords]
        results = await asyncio.gather(*tasks)

    total_time = time.perf_counter() - start_time
    latencies = [r["latency"] for r in results]

    # Статистика
    sorted_lat = sorted(latencies)
    p50 = statistics.median(sorted_lat)
    p99_idx = int(len(sorted_lat) * 0.99)
    p99 = sorted_lat[p99_idx] if p99_idx < len(sorted_lat) else sorted_lat[-1]
    throughput = len(results) / total_time

    print("\n" + "=" * 50)
    print("Результат теста")
    print(f"Общее время: {total_time:.2f} сек")
    print(f"Throughput: {throughput:.2f} req/s")
    print(f"P50 latency: {p50:.2f} ms")
    print(f"P99 latency: {p99:.2f} ms")
    print("=" * 50 + "\n")


if __name__ == "__main__":
    asyncio.run(run_load_test(num_requests=1000, concurrency=50))