from contextlib import asynccontextmanager

from app.api.routes.auth import router as auth_router
from fastapi import Depends, FastAPI
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.routes.explanations import router as explanations_router
from app.api.routes.me import router as me_router
from app.api.routes.products import router as products_router
from app.api.routes.recommendations import router as recommendations_router
from app.api.routes.users import router as users_router
from app.db.schema_compat import ensure_database_schema
from app.db.session import get_db_session, get_engine


@asynccontextmanager
async def lifespan(_: FastAPI):
    ensure_database_schema(get_engine())
    yield


app = FastAPI(
    title="Skintelligent Backend",
    version="0.1.0",
    description=(
        "FastAPI backend for personalized skincare recommendations using database-backed "
        "storage and explainable scoring."
    ),
    lifespan=lifespan,
)


@app.get("/health", tags=["health"])
def healthcheck(session: Session = Depends(get_db_session)) -> dict[str, str]:
    session.execute(text("SELECT 1"))
    return {"status": "ok"}


app.include_router(auth_router)
app.include_router(me_router)
app.include_router(users_router)
app.include_router(products_router)
app.include_router(recommendations_router)
app.include_router(explanations_router)
