import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.deps import build_services, set_services
from app.api.routes import admin, auth, public
from app.core.config import get_settings
from app.core.limits import LimitsMiddleware
from app.db.session import init_db

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    init_db(settings.database_url)
    set_services(build_services(settings))
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="JanSahayak AI", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Content-Type", "X-CSRF-Token"],
        allow_credentials=True,
    )
    # Added last so it runs first: limits apply before CORS handling and routing.
    app.add_middleware(LimitsMiddleware, settings=settings)
    app.include_router(public.router)
    app.include_router(auth.router)
    app.include_router(admin.router)
    return app


app = create_app()
