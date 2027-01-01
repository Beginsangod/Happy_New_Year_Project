from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.redis_client import redis
from app.routes.join import router as join_router
from app.routes.answers import router as answers_router
from app.routes.upload import router as upload_router
from app.routes.final_question import router as final_question_router
from app.routes.review import router as review_router
from app.routes.gallery import router as gallery_router
from app.routes.leaderboard import router as leaderboard_router


app = FastAPI(title="Happy New Year API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        # "http://localhost:5173",
        # "http://127.0.0.1:5173",
        # "http://localhost:4173",
        # "http://127.0.0.1:4173",
        # "http://192.168.56.1:5173/"
        "https://happy-new-year-project-tau.vercel.app/"
    ],
    # allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health():
    redis.set("health", "ok")
    return {"status": redis.get("health")}


app.include_router(join_router)
app.include_router(answers_router)
app.include_router(upload_router)
app.include_router(final_question_router)
app.include_router(review_router)
app.include_router(gallery_router)
app.include_router(leaderboard_router)