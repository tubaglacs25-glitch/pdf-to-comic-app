import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import settings
from .db import init_db
from .errors import ApiError
from .routers import assets, comics, documents, shares
from .schemas import HealthInfo
from .services.assets import ASSETS_DIR

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
)
logger = logging.getLogger("comic_study")


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Comic Study API",
    description="Turns a study PDF into a comic. Step 5: lazy panels with diagrams, exam summary and read-only share links.",
    version="0.5.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)

app.include_router(documents.router, prefix="/api")
app.include_router(assets.router, prefix="/api")
app.include_router(comics.router, prefix="/api")
app.include_router(shares.router, prefix="/api")
app.mount(
    "/assets/openpeeps",
    StaticFiles(directory=ASSETS_DIR / "openpeeps"),
    name="openpeeps",
)


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse(url="/docs")


@app.get("/api/health", response_model=HealthInfo, tags=["meta"])
def health() -> HealthInfo:
    return HealthInfo(
        status="ok",
        llm_configured=settings.llm_configured,
        llm_provider=settings.llm_provider,
        llm_model=settings.llm_model_name,
    )


@app.exception_handler(ApiError)
async def handle_api_error(_: Request, exc: ApiError) -> JSONResponse:
    headers = (
        {"Retry-After": str(exc.retry_after_s)}
        if exc.retry_after_s is not None
        else None
    )
    return JSONResponse(status_code=exc.status_code, content=exc.to_dict(), headers=headers)


@app.exception_handler(RequestValidationError)
async def handle_validation_error(
    _: Request, exc: RequestValidationError
) -> JSONResponse:
    details = [
        {
            "loc": ".".join(str(part) for part in error.get("loc", [])),
            "msg": error.get("msg", "Invalid value"),
        }
        for error in exc.errors()[:5]
    ]
    return JSONResponse(
        status_code=422,
        content={
            "error": {
                "code": "validation_error",
                "message": "Some fields are missing or invalid.",
                "details": details,
            }
        },
    )


@app.exception_handler(StarletteHTTPException)
async def handle_http_error(
    _: Request, exc: StarletteHTTPException
) -> JSONResponse:
    code = {404: "not_found", 405: "method_not_allowed"}.get(
        exc.status_code, "http_error"
    )
    if exc.status_code == 404:
        message = "We couldn't find that."
    elif isinstance(exc.detail, str):
        message = exc.detail
    else:
        message = "Request failed."
    return JSONResponse(
        status_code=exc.status_code,
        content={"error": {"code": code, "message": message}},
        headers=exc.headers,
    )


@app.exception_handler(Exception)
async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    logger.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={
            "error": {
                "code": "internal_error",
                "message": "Something went wrong on our side. Please try again.",
            }
        },
    )
