from fastapi import FastAPI

from .routes import router

app = FastAPI(title="Inventory")
app.include_router(router, prefix="/v1")
