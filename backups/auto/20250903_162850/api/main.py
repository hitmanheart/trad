from fastapi import FastAPI

from api.endpoints import router as api_router





def read_root():
return {"message": "Welcome to the Trading System API"}
