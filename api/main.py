from fastapi import FastAPI

from api import endpoints

app = FastAPI(
    title="Trading System API",
    description="API for managing and monitoring trading strategies and their evolution.",
    version="1.0.0",
)


@app.get("/")
def read_root():
    return {"message": "Welcome to the Trading System API"}


app.include_router(endpoints.router, prefix="/api/v1", tags=["evolution"])
