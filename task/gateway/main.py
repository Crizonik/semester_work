import os
import uuid
import json
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import redis.asyncio as aioredis


class PrefixRequest(BaseModel):
    prefix: str


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.redis = aioredis.from_url(
        os.getenv("REDIS_URL", "redis://redis:6379"),
        decode_responses=True,
        retry_on_timeout=True
    )
    await app.state.redis.ping()
    yield
    await app.state.redis.aclose()


app = FastAPI(lifespan=lifespan, title="K-Anonymity Gateway")


@app.post("/check")
async def check_password(req: PrefixRequest):
    if len(req.prefix) != 5:
        raise HTTPException(400, "Prefix must be exactly 5 characters")

    request_id = str(uuid.uuid4())

    lookup_msg = json.dumps({
        "request_id": request_id,
        "prefix": req.prefix
    })

    audit_msg = json.dumps({
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "prefix": req.prefix,
        "request_id": request_id
    })

    redis_client: aioredis.Redis = app.state.redis

    await asyncio.gather(
        redis_client.lpush("queue:lookup_requests", lookup_msg),
        redis_client.lpush("queue:audit_events", audit_msg)
    )

    try:
        result = await redis_client.brpop(
            f"queue:lookup_responses:{request_id}",
            timeout=5
        )
    except Exception as e:
        raise HTTPException(500, f"Redis communication error: {e}")

    if result is None:
        raise HTTPException(504, "Lookup worker timeout")

    _, response_json = result
    response_data = json.loads(response_json)

    return response_data