from contextlib import asynccontextmanager
import logging
import os

import anyio
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware

from app.redis_client import redis
from app.routes.join import router as join_router
from app.routes.answers import router as answers_router
from app.routes.upload import router as upload_router
from app.routes.final_question import router as final_question_router
from app.routes.review import router as review_router
from app.routes.gallery import router as gallery_router
from app.routes.leaderboard import router as leaderboard_router
from app.routes.resume import router as resume_router
from app.routes.user_groups import router as user_groups_router
from app.routes.admin import router as admin_router
from app.routes.auth import router as auth_router


@asynccontextmanager
async def lifespan(_app: FastAPI):
    anyio.to_thread.current_default_thread_limiter().total_tokens = 8
    yield


app = FastAPI(title="Happy New Year API", lifespan=lifespan)
logger = logging.getLogger(__name__)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        os.getenv("FRONTEND_URL", "https://happy-new-year-project-tau.vercel.app").rstrip("/"),
        "https://happy-new-year-project-tau.vercel.app",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ],
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type"],
    allow_credentials=True,
)


@app.get("/api/health")
def health():
    try:
        redis.ping()
    except Exception as exc:
        logger.exception("Redis health check failed")
        raise HTTPException(status_code=503, detail="Redis indisponible") from exc
    return {"status": "ok", "redis": "ok"}


app.include_router(join_router)
app.include_router(answers_router)
app.include_router(upload_router)
app.include_router(final_question_router)
app.include_router(review_router)
app.include_router(gallery_router)
app.include_router(leaderboard_router)
app.include_router(resume_router)
app.include_router(user_groups_router)
app.include_router(admin_router)
app.include_router(auth_router)