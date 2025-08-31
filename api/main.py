from fastapi import FastAPI

from api.endpoints import router as api_router

app = FastAPI(
    title="Trading System API",
    description="API for interacting with the AI trading system, including strategy evolution results.",
    version="1.0.0",
)

app.include_router(api_router, prefix="/api/v1")


@app.get("/")
def read_root():
    return {"message": "Welcome to the Trading System API"}
