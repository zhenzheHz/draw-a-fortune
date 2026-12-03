#!/usr/bin/env python3
"""每日備份 SQLite 資料庫。

使用 sqlite3 的 online backup API，bot 執行中（WAL 模式）備份也安全。
備份完會跑 integrity_check，並只保留最新的 N 份。

用法：
    python scripts/backup_db.py                       # 讀 .env 的 DB_PATH，備份到 backups/
    python scripts/backup_db.py --db fortune.db --out /var/backups/fortune --keep 30
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

BASE_DIR = Path(__file__).resolve().parent.parent
PREFIX = "fortune-"


def default_db_path() -> Path:
    try:
        from dotenv import load_dotenv

        load_dotenv(BASE_DIR / ".env")
    except ImportError:
        pass
    path = Path(os.getenv("DB_PATH", "fortune.db"))
    return path if path.is_absolute() else BASE_DIR / path


def backup(db_path: Path, out_dir: Path, keep: int) -> Path:
    if not db_path.is_file():
        raise FileNotFoundError(f"找不到資料庫：{db_path}")
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(ZoneInfo("Asia/Taipei")).strftime("%Y%m%d-%H%M%S")
    target = out_dir / f"{PREFIX}{stamp}.db"
    tmp = target.with_suffix(".db.part")

    src = sqlite3.connect(db_path, timeout=30)
    dst = sqlite3.connect(tmp)
    try:
        src.backup(dst)
        result = dst.execute("PRAGMA integrity_check").fetchone()[0]
        if result != "ok":
            raise RuntimeError(f"備份檔 integrity_check 失敗：{result}")
    finally:
        dst.close()
        src.close()
    tmp.replace(target)

    backups = sorted(out_dir.glob(f"{PREFIX}*.db"))
    for old in backups[:-keep] if keep > 0 else []:
        old.unlink()
    return target


def main() -> int:
    parser = argparse.ArgumentParser(description="備份運勢 bot 的 SQLite 資料庫")
    parser.add_argument("--db", type=Path, default=None, help="資料庫路徑（預設讀 .env 的 DB_PATH）")
    parser.add_argument("--out", type=Path, default=BASE_DIR / "backups", help="備份輸出資料夾")
    parser.add_argument("--keep", type=int, default=14, help="保留最新幾份（預設 14）")
    args = parser.parse_args()

    try:
        target = backup(args.db or default_db_path(), args.out, args.keep)
    except Exception as exc:  # noqa: BLE001
        print(f"備份失敗：{exc}", file=sys.stderr)
        return 1
    print(f"備份完成：{target}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
