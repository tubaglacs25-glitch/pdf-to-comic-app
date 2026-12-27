import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
PROJECT_DIR = BACKEND_DIR.parent

# Local dev: backend/.env first, then the v0-managed project env file.
# Real environment variables always win because override is False.
load_dotenv(BACKEND_DIR / ".env")
load_dotenv(PROJECT_DIR / ".env.development.local")

LLM_PROVIDERS = ("gemini", "fake")


def _int_env(name: str, default: int) -> int:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


def _float_env(name: str, default: float) -> float:
    raw = os.getenv(name, "").strip()
    if not raw:
        return default
    try:
        return float(raw)
    except ValueError:
        return default


@dataclass
class Settings:
    data_dir: Path
    database_path: Path
    max_pages: int
    max_file_bytes: int
    chunk_size: int
    video_max_pages: int
    allowed_origins: list[str]
    frontend_base_url: str
    llm_provider: str
    gemini_api_key: str
    gemini_model: str
    gemini_timeout_s: float
    concepts_max: int

    @classmethod
    def from_env(cls) -> "Settings":
        default_data_dir = "/tmp/data" if os.getenv("VERCEL") else "data"
        raw_data_dir = os.getenv("DATA_DIR", "").strip() or default_data_dir
        data_dir = Path(raw_data_dir).expanduser()
        if not data_dir.is_absolute():
            data_dir = (BACKEND_DIR / data_dir).resolve()
        raw_origins = os.getenv(
            "ALLOWED_ORIGINS", "http://localhost:3000,http://127.0.0.1:3000"
        )
        origins = [origin.strip() for origin in raw_origins.split(",") if origin.strip()]
        # Share links are built from FRONTEND_BASE_URL; when it is unset, fall back
        # to the Vercel deployment URL or the first allowed origin.
        vercel_url = (
            os.getenv("VERCEL_PROJECT_PRODUCTION_URL", "").strip()
            or os.getenv("VERCEL_URL", "").strip()
        )
        frontend_base = (
            os.getenv("FRONTEND_BASE_URL", "").strip().rstrip("/")
            or (f"https://{vercel_url}" if vercel_url else "")
            or (origins[0] if origins else "")
            or "http://localhost:3000"
        )
        provider = os.getenv("LLM_PROVIDER", "").strip().lower() or "gemini"
        return cls(
            data_dir=data_dir,
            database_path=data_dir / "comic.db",
            max_pages=_int_env("MAX_PAGES", 20),
            max_file_bytes=_int_env("MAX_FILE_BYTES", 25 * 1024 * 1024),
            chunk_size=_int_env("PANEL_CHUNK_SIZE", 3),
            video_max_pages=_int_env("VIDEO_MAX_PAGES", 6),
            allowed_origins=origins,
            frontend_base_url=frontend_base,
            llm_provider=provider,
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            gemini_model=os.getenv("GEMINI_MODEL", "").strip(),
            gemini_timeout_s=_float_env("GEMINI_TIMEOUT_S", 45.0),
            concepts_max=max(3, min(_int_env("CONCEPTS_MAX", 12), 12)),
        )

    @property
    def llm_configured(self) -> bool:
        # Fake mode is an explicit opt-in for offline demos and tests.
        if self.llm_provider == "fake":
            return True
        return bool(self.gemini_api_key and self.gemini_model)

    @property
    def llm_model_name(self) -> str | None:
        if self.llm_provider == "fake":
            return "fake"
        return self.gemini_model or None


settings = Settings.from_env()
