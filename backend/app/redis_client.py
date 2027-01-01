import httpx
import os

from dotenv import load_dotenv
from upstash_redis import Redis


load_dotenv()

redis = Redis(
    url=os.getenv("UPSTASH_REDIS_REST_URL"),
    token=os.getenv("UPSTASH_REDIS_REST_TOKEN"),
    rest_retries=1,
    rest_retry_interval=0.2,
    allow_telemetry=False,
)
# The Upstash client doesn't expose HTTP timeout settings in its public constructor.
redis._http._client.close()
redis._http._client = httpx.Client(
    timeout=httpx.Timeout(3.0, connect=1.5),
    limits=httpx.Limits(max_connections=40, max_keepalive_connections=20),
)
