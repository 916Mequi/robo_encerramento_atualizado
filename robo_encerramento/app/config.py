from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
UPLOAD_DIR = DATA_DIR / "uploads"
OUTPUT_DIR = DATA_DIR / "outputs"
PROFILE_DIR = DATA_DIR / "browser_profile"
LOG_DIR = BASE_DIR / "logs"
SCREENSHOT_DIR = BASE_DIR / "screenshots"
DB_PATH = BASE_DIR / "jobs.db"


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "Robo Encerramento GCPJ")
    host: str = os.getenv("APP_HOST", "127.0.0.1")
    port: int = int(os.getenv("APP_PORT", "8000"))
    debug: bool = os.getenv("APP_DEBUG", "true").lower() == "true"
    remote_debugging_url: str = os.getenv("REMOTE_DEBUGGING_URL", "http://127.0.0.1:9222")
    browser_mode: str = os.getenv("BROWSER_MODE", "cdp")
    headless: bool = os.getenv("HEADLESS", "false").lower() == "true"
    default_sheet: str = os.getenv("DEFAULT_SHEET", "")
    skip_filled_rows: bool = os.getenv("SKIP_FILLED_ROWS", "true").lower() == "true"
    column_gcpj: str = os.getenv("COLUMN_GCPJ", "A")
    column_data_encerramento: str = os.getenv("COLUMN_DATA_ENCERRAMENTO", "G")
    job_poll_seconds: float = float(os.getenv("JOB_POLL_SECONDS", "1.0"))


settings = Settings()

for directory in [DATA_DIR, UPLOAD_DIR, OUTPUT_DIR, PROFILE_DIR, LOG_DIR, SCREENSHOT_DIR]:
    directory.mkdir(parents=True, exist_ok=True)
