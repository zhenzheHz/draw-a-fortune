"""SQLite 資料層（aiosqlite）。

- 啟動時 CREATE TABLE IF NOT EXISTS 自動建表，不需要手動 migration。
- 抽籤、連簽、祈福、成就全域共用（以 user_id 為單位）；排行只列出該伺服器的成員（guild_members）。
- 使用單一連線；寫入用 asyncio.Lock + BEGIN IMMEDIATE 包成交易，避免並發重複抽籤或超額祈福。
"""

from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import AsyncIterator

import aiosqlite

from core import timeutil

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS draws (
    user_id         INTEGER NOT NULL,
    draw_date       TEXT    NOT NULL,           -- YYYY-MM-DD（Asia/Taipei）
    display_name    TEXT    NOT NULL,           -- 抽籤當下的名稱，排行榜顯示用
    level           TEXT    NOT NULL,
    base_score      INTEGER NOT NULL,
    good_json       TEXT    NOT NULL,           -- [{"name":..,"desc":..}]，存快照，詞庫改了也不影響歷史
    bad_json        TEXT    NOT NULL,
    lucky_color     TEXT    NOT NULL,
    lucky_color_hex TEXT    NOT NULL,
    lucky_number    INTEGER NOT NULL,
    streak          INTEGER NOT NULL,           -- 抽籤當下的連續天數
    guild_id        INTEGER,                    -- 在哪裡抽的（僅參考，DM 為 NULL）
    created_at      TEXT    NOT NULL,
    PRIMARY KEY (user_id, draw_date)
);
CREATE INDEX IF NOT EXISTS idx_draws_date ON draws(draw_date);

CREATE TABLE IF NOT EXISTS streaks (
    user_id   INTEGER PRIMARY KEY,
    current   INTEGER NOT NULL DEFAULT 0,
    best      INTEGER NOT NULL DEFAULT 0,
    last_date TEXT
);

CREATE TABLE IF NOT EXISTS blessings (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    giver_id    INTEGER NOT NULL,
    receiver_id INTEGER NOT NULL,
    bless_date  TEXT    NOT NULL,
    guild_id    INTEGER,
    created_at  TEXT    NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bless_giver    ON blessings(giver_id, bless_date);
CREATE INDEX IF NOT EXISTS idx_bless_receiver ON blessings(receiver_id, bless_date);

CREATE TABLE IF NOT EXISTS achievements (
    user_id     INTEGER NOT NULL,
    code        TEXT    NOT NULL,
    unlocked_at TEXT    NOT NULL,
    PRIMARY KEY (user_id, code)
);

-- 預設 intents 拿不到成員名單，改記錄「誰在哪個伺服器用過指令或被祈福」，排行依此篩選
-- display_name 是此人在「這個伺服器」的名稱，排行只用它，不會把其他伺服器的暱稱洩漏過來
CREATE TABLE IF NOT EXISTS guild_members (
    guild_id     INTEGER NOT NULL,
    user_id      INTEGER NOT NULL,
    last_seen    TEXT    NOT NULL,
    display_name TEXT,
    PRIMARY KEY (guild_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_guild_members_user ON guild_members(user_id);
"""

# 舊資料補進新表；INSERT OR IGNORE，重複執行也安全
BACKFILL = """
INSERT OR IGNORE INTO guild_members (guild_id, user_id, last_seen)
    SELECT guild_id, user_id, MAX(created_at) FROM draws
    WHERE guild_id IS NOT NULL GROUP BY guild_id, user_id;
UPDATE guild_members SET display_name = (
    SELECT d.display_name FROM draws d
    WHERE d.user_id = guild_members.user_id AND d.guild_id = guild_members.guild_id
    ORDER BY d.draw_date DESC LIMIT 1
) WHERE display_name IS NULL;
"""

# 舊版資料庫缺少的欄位：(資料表, 欄位, 型別)。CREATE TABLE IF NOT EXISTS 不會補欄位，所以另外補
ADDED_COLUMNS = (("guild_members", "display_name", "TEXT"),)

# 每筆抽籤的「當日分數」= 基礎分 + 當日收到的祈福次數 × 加分
# :gid 為 NULL 時不篩選（全域），否則只算該伺服器的成員
_SCORED_CTE = """
WITH scored AS (
    SELECT d.user_id, d.level, d.draw_date, d.created_at,
           -- 有指定伺服器時只用該伺服器的名稱；沒有紀錄才退回抽籤當下的名稱
           COALESCE(
               (SELECT gm.display_name FROM guild_members gm
                WHERE gm.guild_id = :gid AND gm.user_id = d.user_id),
               d.display_name
           ) AS display_name,
           d.base_score + :bonus * (
               SELECT COUNT(*) FROM blessings b
               WHERE b.receiver_id = d.user_id AND b.bless_date = d.draw_date
           ) AS score
    FROM draws d
    WHERE d.draw_date BETWEEN :start AND :end
      AND (:gid IS NULL OR d.user_id IN (SELECT user_id FROM guild_members WHERE guild_id = :gid))
)
"""

_DAY_RANKED = (
    _SCORED_CTE
    + """
, ranked AS (
    SELECT user_id, display_name, level, score, created_at,
           RANK() OVER (ORDER BY score DESC) AS rnk
    FROM scored
)
"""
)

_WEEK_RANKED = (
    _SCORED_CTE
    + """
, agg AS (
    SELECT user_id, AVG(score) AS avg_score, COUNT(*) AS days
    FROM scored GROUP BY user_id
    HAVING COUNT(*) >= :min_days
), ranked AS (
    SELECT agg.user_id, agg.avg_score, agg.days,
           (SELECT s.display_name FROM scored s WHERE s.user_id = agg.user_id
            ORDER BY s.draw_date DESC LIMIT 1) AS display_name,
           RANK() OVER (ORDER BY agg.avg_score DESC, agg.days DESC) AS rnk
    FROM agg
)
"""
)


@dataclass(frozen=True)
class DrawRecord:
    user_id: int
    draw_date: str
    display_name: str
    level: str
    base_score: int
    good: list[dict[str, str]]
    bad: list[dict[str, str]]
    lucky_color: str
    lucky_color_hex: str
    lucky_number: int
    streak: int
    created_at: str

    @classmethod
    def from_row(cls, row: aiosqlite.Row) -> "DrawRecord":
        return cls(
            user_id=row["user_id"],
            draw_date=row["draw_date"],
            display_name=row["display_name"],
            level=row["level"],
            base_score=row["base_score"],
            good=json.loads(row["good_json"]),
            bad=json.loads(row["bad_json"]),
            lucky_color=row["lucky_color"],
            lucky_color_hex=row["lucky_color_hex"],
            lucky_number=row["lucky_number"],
            streak=row["streak"],
            created_at=row["created_at"],
        )


@dataclass(frozen=True)
class BlessResult:
    status: str  # "ok" | "self" | "limit"
    used: int  # 送出者今天已用次數（含這次）
    received_today: int  # 對方今天收到的祈福次數（含這次）


@dataclass(frozen=True)
class DayRank:
    rank: int
    user_id: int
    display_name: str
    level: str
    score: int


@dataclass(frozen=True)
class WeekRank:
    rank: int
    user_id: int
    display_name: str
    avg_score: float
    days: int


class Database:
    def __init__(self, path: Path | str) -> None:
        self.path = str(path)
        self._conn: aiosqlite.Connection | None = None
        self._lock = asyncio.Lock()

    # ---------- 連線與交易 ----------

    async def connect(self) -> None:
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self.path, isolation_level=None)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.execute("PRAGMA journal_mode=WAL")
        await self._conn.execute("PRAGMA busy_timeout=5000")
        await self._conn.executescript(SCHEMA)
        for table, column, sql_type in ADDED_COLUMNS:
            async with self._conn.execute(f"PRAGMA table_info({table})") as cur:
                existing = {row["name"] for row in await cur.fetchall()}
            if column not in existing:
                await self._conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}")
                log.info("資料表 %s 新增欄位 %s", table, column)
        await self._conn.executescript(BACKFILL)
        log.info("資料庫已連線：%s", self.path)

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("Database 尚未 connect()")
        return self._conn

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[aiosqlite.Connection]:
        async with self._lock:
            await self.conn.execute("BEGIN IMMEDIATE")
            try:
                yield self.conn
            except BaseException:
                await self.conn.execute("ROLLBACK")
                raise
            else:
                await self.conn.execute("COMMIT")

    async def _fetchone(self, sql: str, params: tuple | dict = ()) -> aiosqlite.Row | None:
        async with self.conn.execute(sql, params) as cur:
            return await cur.fetchone()

    async def _fetchall(self, sql: str, params: tuple | dict = ()) -> list[aiosqlite.Row]:
        async with self.conn.execute(sql, params) as cur:
            return list(await cur.fetchall())

    async def _scalar(self, sql: str, params: tuple | dict = ()) -> int:
        row = await self._fetchone(sql, params)
        return int(row[0]) if row and row[0] is not None else 0

    # ---------- 抽籤 ----------

    async def get_draw(self, user_id: int, day: date) -> DrawRecord | None:
        row = await self._fetchone(
            "SELECT * FROM draws WHERE user_id = ? AND draw_date = ?", (user_id, day.isoformat())
        )
        return DrawRecord.from_row(row) if row else None

    async def record_draw(
        self,
        *,
        user_id: int,
        day: date,
        display_name: str,
        level: str,
        base_score: int,
        good: list[dict[str, str]],
        bad: list[dict[str, str]],
        lucky_color: str,
        lucky_color_hex: str,
        lucky_number: int,
        guild_id: int | None,
    ) -> tuple[DrawRecord, bool]:
        """寫入今日抽籤並更新連續簽到。已抽過則回傳既有紀錄與 False。"""
        today = day.isoformat()
        yesterday = (day - timedelta(days=1)).isoformat()
        async with self.transaction() as conn:
            async with conn.execute(
                "SELECT * FROM draws WHERE user_id = ? AND draw_date = ?", (user_id, today)
            ) as cur:
                existing = await cur.fetchone()
            if existing:
                return DrawRecord.from_row(existing), False

            async with conn.execute(
                "SELECT current, best, last_date FROM streaks WHERE user_id = ?", (user_id,)
            ) as cur:
                srow = await cur.fetchone()
            current = srow["current"] + 1 if srow and srow["last_date"] == yesterday else 1
            best = max(current, srow["best"] if srow else 0)

            await conn.execute(
                """INSERT INTO draws (user_id, draw_date, display_name, level, base_score,
                       good_json, bad_json, lucky_color, lucky_color_hex, lucky_number,
                       streak, guild_id, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    user_id,
                    today,
                    display_name,
                    level,
                    base_score,
                    json.dumps(good, ensure_ascii=False),
                    json.dumps(bad, ensure_ascii=False),
                    lucky_color,
                    lucky_color_hex,
                    lucky_number,
                    current,
                    guild_id,
                    timeutil.timestamp(),
                ),
            )
            await conn.execute(
                """INSERT INTO streaks (user_id, current, best, last_date) VALUES (?, ?, ?, ?)
                   ON CONFLICT(user_id) DO UPDATE SET
                       current = excluded.current, best = excluded.best, last_date = excluded.last_date""",
                (user_id, current, best, today),
            )
            async with conn.execute(
                "SELECT * FROM draws WHERE user_id = ? AND draw_date = ?", (user_id, today)
            ) as cur:
                row = await cur.fetchone()
        return DrawRecord.from_row(row), True

    async def get_streak(self, user_id: int, today: date) -> tuple[int, int]:
        """回傳 (目前連續天數, 最佳紀錄)。最後一次抽籤早於昨天視為已斷，目前天數為 0。"""
        row = await self._fetchone(
            "SELECT current, best, last_date FROM streaks WHERE user_id = ?", (user_id,)
        )
        if not row:
            return 0, 0
        alive = {today.isoformat(), (today - timedelta(days=1)).isoformat()}
        current = row["current"] if row["last_date"] in alive else 0
        return current, row["best"]

    async def get_draws_between(self, user_id: int, start: date, end: date) -> list[DrawRecord]:
        rows = await self._fetchall(
            """SELECT * FROM draws WHERE user_id = ? AND draw_date BETWEEN ? AND ?
               ORDER BY draw_date""",
            (user_id, start.isoformat(), end.isoformat()),
        )
        return [DrawRecord.from_row(r) for r in rows]

    async def recent_draws(self, user_id: int, limit: int) -> list[DrawRecord]:
        rows = await self._fetchall(
            "SELECT * FROM draws WHERE user_id = ? ORDER BY draw_date DESC LIMIT ?",
            (user_id, limit),
        )
        return [DrawRecord.from_row(r) for r in rows]

    async def draw_count(self, user_id: int) -> int:
        return await self._scalar("SELECT COUNT(*) FROM draws WHERE user_id = ?", (user_id,))

    async def level_count(self, user_id: int, level: str) -> int:
        return await self._scalar(
            "SELECT COUNT(*) FROM draws WHERE user_id = ? AND level = ?", (user_id, level)
        )

    async def activity_count(self, user_id: int, activity: str, *, good: bool) -> int:
        """累計有幾天在宜（good=True）或忌（good=False）抽到這個項目。"""
        column = "good_json" if good else "bad_json"
        return await self._scalar(
            f"""SELECT COUNT(*) FROM draws d, json_each(d.{column}) j
                WHERE d.user_id = ? AND json_extract(j.value, '$.name') = ?""",
            (user_id, activity),
        )

    async def lucky_number_count(self, user_id: int, number: int) -> int:
        return await self._scalar(
            "SELECT COUNT(*) FROM draws WHERE user_id = ? AND lucky_number = ?", (user_id, number)
        )

    async def combo_count(
        self, user_id: int, *, level: str | None = None, good: str | None = None, bad: str | None = None
    ) -> int:
        """同一天同時符合：抽到 level、宜裡有 good、忌裡有 bad（沒指定的條件不限）。"""
        sql = "SELECT COUNT(*) FROM draws d WHERE d.user_id = ?"
        params: list[object] = [user_id]
        if level is not None:
            sql += " AND d.level = ?"
            params.append(level)
        for column, name in (("good_json", good), ("bad_json", bad)):
            if name is not None:
                sql += (
                    f" AND EXISTS (SELECT 1 FROM json_each(d.{column}) j"
                    " WHERE json_extract(j.value, '$.name') = ?)"
                )
                params.append(name)
        return await self._scalar(sql, tuple(params))

    async def distinct_levels(self, user_id: int) -> set[str]:
        rows = await self._fetchall("SELECT DISTINCT level FROM draws WHERE user_id = ?", (user_id,))
        return {r["level"] for r in rows}

    # ---------- 祈福 ----------

    async def try_bless(
        self,
        *,
        giver_id: int,
        receiver_id: int,
        day: date,
        daily_limit: int,
        guild_id: int | None = None,
    ) -> BlessResult:
        today = day.isoformat()
        async with self.transaction() as conn:
            async with conn.execute(
                "SELECT COUNT(*) FROM blessings WHERE giver_id = ? AND bless_date = ?",
                (giver_id, today),
            ) as cur:
                used = (await cur.fetchone())[0]
            async with conn.execute(
                "SELECT COUNT(*) FROM blessings WHERE receiver_id = ? AND bless_date = ?",
                (receiver_id, today),
            ) as cur:
                received = (await cur.fetchone())[0]

            if giver_id == receiver_id:
                return BlessResult("self", used, received)
            if used >= daily_limit:
                return BlessResult("limit", used, received)

            await conn.execute(
                """INSERT INTO blessings (giver_id, receiver_id, bless_date, guild_id, created_at)
                   VALUES (?, ?, ?, ?, ?)""",
                (giver_id, receiver_id, today, guild_id, timeutil.timestamp()),
            )
        return BlessResult("ok", used + 1, received + 1)

    async def blessings_given_on(self, giver_id: int, day: date) -> int:
        return await self._scalar(
            "SELECT COUNT(*) FROM blessings WHERE giver_id = ? AND bless_date = ?",
            (giver_id, day.isoformat()),
        )

    async def blessings_received_on(self, receiver_id: int, day: date) -> int:
        return await self._scalar(
            "SELECT COUNT(*) FROM blessings WHERE receiver_id = ? AND bless_date = ?",
            (receiver_id, day.isoformat()),
        )

    async def total_blessings_given(self, giver_id: int) -> int:
        return await self._scalar("SELECT COUNT(*) FROM blessings WHERE giver_id = ?", (giver_id,))

    async def total_blessings_received(self, receiver_id: int) -> int:
        return await self._scalar(
            "SELECT COUNT(*) FROM blessings WHERE receiver_id = ?", (receiver_id,)
        )

    # ---------- 排行 ----------

    async def leaderboard_day(
        self,
        day: date,
        bonus: int,
        limit: int,
        user_id: int | None = None,
        guild_id: int | None = None,
    ) -> tuple[list[DayRank], DayRank | None]:
        """guild_id 為 None 時是全域排行，否則只列該伺服器的成員。"""
        params = {"bonus": bonus, "start": day.isoformat(), "end": day.isoformat(), "gid": guild_id}
        rows = await self._fetchall(
            _DAY_RANKED + "SELECT * FROM ranked ORDER BY rnk, created_at LIMIT :limit",
            {**params, "limit": limit},
        )
        top = [self._day_rank(r) for r in rows]
        mine = None
        if user_id is not None:
            row = await self._fetchone(
                _DAY_RANKED + "SELECT * FROM ranked WHERE user_id = :uid", {**params, "uid": user_id}
            )
            mine = self._day_rank(row) if row else None
        return top, mine

    async def leaderboard_week(
        self,
        start: date,
        end: date,
        bonus: int,
        limit: int,
        user_id: int | None = None,
        guild_id: int | None = None,
        min_days: int = 1,
    ) -> tuple[list[WeekRank], WeekRank | None]:
        """依平均分排序；本週抽籤天數未達 min_days 的人不上榜。"""
        params = {
            "bonus": bonus,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "gid": guild_id,
            "min_days": min_days,
        }
        rows = await self._fetchall(
            _WEEK_RANKED + "SELECT * FROM ranked ORDER BY rnk LIMIT :limit",
            {**params, "limit": limit},
        )
        top = [self._week_rank(r) for r in rows]
        mine = None
        if user_id is not None:
            row = await self._fetchone(
                _WEEK_RANKED + "SELECT * FROM ranked WHERE user_id = :uid",
                {**params, "uid": user_id},
            )
            mine = self._week_rank(row) if row else None
        return top, mine

    async def daily_score(self, user_id: int, day: date, bonus: int) -> int | None:
        row = await self._fetchone(
            _SCORED_CTE + "SELECT score FROM scored WHERE user_id = :uid",
            {"bonus": bonus, "start": day.isoformat(), "end": day.isoformat(), "gid": None, "uid": user_id},
        )
        return int(row["score"]) if row else None

    @staticmethod
    def _day_rank(r: aiosqlite.Row) -> DayRank:
        return DayRank(r["rnk"], r["user_id"], r["display_name"], r["level"], int(r["score"]))

    @staticmethod
    def _week_rank(r: aiosqlite.Row) -> WeekRank:
        return WeekRank(
            r["rnk"], r["user_id"], r["display_name"] or str(r["user_id"]), float(r["avg_score"]), r["days"]
        )

    # ---------- 成就 ----------

    async def unlock_achievement(self, user_id: int, code: str) -> bool:
        """解鎖成就；回傳 True 代表是這次新解鎖。"""
        async with self.transaction() as conn:
            cur = await conn.execute(
                "INSERT OR IGNORE INTO achievements (user_id, code, unlocked_at) VALUES (?, ?, ?)",
                (user_id, code, timeutil.timestamp()),
            )
            return cur.rowcount == 1

    async def get_achievements(self, user_id: int) -> dict[str, str]:
        rows = await self._fetchall(
            "SELECT code, unlocked_at FROM achievements WHERE user_id = ?", (user_id,)
        )
        return {r["code"]: r["unlocked_at"] for r in rows}

    async def draw_days_between(self, user_id: int, start: date, end: date) -> int:
        return await self._scalar(
            "SELECT COUNT(*) FROM draws WHERE user_id = ? AND draw_date BETWEEN ? AND ?",
            (user_id, start.isoformat(), end.isoformat()),
        )

    # ---------- 伺服器成員 ----------

    async def touch_member(
        self, guild_id: int, user_id: int, display_name: str | None = None
    ) -> None:
        """記錄此人屬於這個伺服器（用過指令或被祈福），以及他在這個伺服器的名稱。"""
        async with self.transaction() as conn:
            await conn.execute(
                """INSERT INTO guild_members (guild_id, user_id, last_seen, display_name)
                   VALUES (?, ?, ?, ?)
                   ON CONFLICT(guild_id, user_id) DO UPDATE SET
                       last_seen = excluded.last_seen,
                       display_name = COALESCE(excluded.display_name, guild_members.display_name)""",
                (guild_id, user_id, timeutil.timestamp(), display_name),
            )

    async def remove_member(self, guild_id: int, user_id: int) -> None:
        async with self.transaction() as conn:
            await conn.execute(
                "DELETE FROM guild_members WHERE guild_id = ? AND user_id = ?", (guild_id, user_id)
            )

    async def forget_guild(self, guild_id: int) -> None:
        """bot 離開伺服器時清掉該伺服器的成員名單（抽籤紀錄保留）。"""
        async with self.transaction() as conn:
            await conn.execute("DELETE FROM guild_members WHERE guild_id = ?", (guild_id,))
