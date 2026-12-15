from fastapi import FastAPI

from .routes import router

app = FastAPI(title="Payments")
app.include_router(router, prefix="/v1")
