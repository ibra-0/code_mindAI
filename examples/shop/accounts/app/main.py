from fastapi import FastAPI

from .routes import router

app = FastAPI(title="Accounts")
app.include_router(router, prefix="/v1")
