from fastapi import FastAPI

from app.core.config import settings
from app.routers.health import router as health_router
from app.routers.schema import router as schema_router
from app.routers.database import router as database_router
from app.routers.query import router as query_router
from app.routers.history import router as history_router
from app.routers.auth import router as auth_router

app = FastAPI(
    title=settings.APP_NAME,
    version=settings.APP_VERSION,
)


app.include_router(health_router)
app.include_router(auth_router)
app.include_router(schema_router)
app.include_router(database_router)
app.include_router(query_router)
app.include_router(history_router)