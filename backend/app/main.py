from fastapi import FastAPI

from app.api.v1.endpoints.http_demo import router as http_demo_router

app = FastAPI(
    title="InvoMind API",
    description="Agentic AI-Based Intelligent Invoice Processing System Backend",
    version="0.1.0",
)

app.include_router(http_demo_router)


@app.get("/")
async def root() -> dict[str, str]:
    return {"message": "InvoMind backend is running"}


@app.get("/health")
async def health_check() -> dict[str, str]:
    return {"status": "ok"}
