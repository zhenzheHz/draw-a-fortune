"""讀取 .env 設定與全域常數。"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
TZ = ZoneInfo("Asia/Taipei")


@dataclass(frozen=True)
class Settings:
    token: str
    guild_id: int | None
    db_path: Path
    log_level: str
    log_dir: Path


def load_settings() -> Settings:
    load_dotenv(BASE_DIR / ".env")

    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        raise RuntimeError("缺少 DISCORD_TOKEN，請在 .env 設定（可參考 .env.example）")

    raw_guild = os.getenv("GUILD_ID", "").strip()
    try:
        guild_id = int(raw_guild) if raw_guild else None
    except ValueError as exc:
        raise RuntimeError(f"GUILD_ID 必須是數字，目前是 {raw_guild!r}") from exc

    db_path = Path(os.getenv("DB_PATH", "fortune.db"))
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path

    log_dir = Path(os.getenv("LOG_DIR", "logs"))
    if not log_dir.is_absolute():
        log_dir = BASE_DIR / log_dir

    return Settings(
        token=token,
        guild_id=guild_id,
        db_path=db_path,
        log_level=os.getenv("LOG_LEVEL", "INFO").upper(),
        log_dir=log_dir,
    )
