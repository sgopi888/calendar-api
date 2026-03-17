from fastapi import FastAPI
from dotenv import load_dotenv
import os

from calendar_router import router as calendar_router

load_dotenv()

app = FastAPI(
    title="NeuroHeart Calendar API",
    version="1.0"
)

app.include_router(calendar_router)

@app.get("/")
def root():
    return {"status": "running"}