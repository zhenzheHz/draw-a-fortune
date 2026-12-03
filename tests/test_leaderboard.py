from __future__ import annotations

from datetime import date, timedelta

from db import Database

GUILD_A, GUILD_B = 100, 200
ALICE, BOB, CAROL = 1, 2, 3
MON = date(2026, 11, 30)  # 週一
SUN = MON + timedelta(days=6)


async def draw(db, uid, day, score, guild_id=None):
    await db.record_draw(
        user_id=uid, day=day, display_name=f"user{uid}", level="吉", base_score=score,
        good=[], bad=[], lucky_color="金黃", lucky_color_hex="#F1C40F", lucky_number=7, guild_id=guild_id,
    )


async def test_day_leaderboard_only_lists_guild_members(db):
    await db.touch_member(GUILD_A, ALICE)
    await db.touch_member(GUILD_A, BOB)
    await db.touch_member(GUILD_B, CAROL)
    for uid, score in ((ALICE, 4), (BOB, 6), (CAROL, 7)):
        await draw(db, uid, MON, score)

    top_a, _ = await db.leaderboard_day(MON, bonus=1, limit=10, guild_id=GUILD_A)
    assert [r.user_id for r in top_a] == [BOB, ALICE]
    top_b, _ = await db.leaderboard_day(MON, bonus=1, limit=10, guild_id=GUILD_B)
    assert [r.user_id for r in top_b] == [CAROL]
    # 不是成員就查不到自己的名次
    _, mine = await db.leaderboard_day(MON, bonus=1, limit=10, user_id=CAROL, guild_id=GUILD_A)
    assert mine is None
    # 全域（guild_id=None）全部都在
    top_all, _ = await db.leaderboard_day(MON, bonus=1, limit=10)
    assert [r.user_id for r in top_all] == [CAROL, BOB, ALICE]


async def test_user_in_two_guilds_appears_in_both(db):
    await db.touch_member(GUILD_A, ALICE)
    await db.touch_member(GUILD_B, ALICE)
    await draw(db, ALICE, MON, 5)
    for gid in (GUILD_A, GUILD_B):
        top, _ = await db.leaderboard_day(MON, bonus=1, limit=10, guild_id=gid)
        assert [r.user_id for r in top] == [ALICE]


async def test_week_requires_min_days(db):
    for uid in (ALICE, BOB):
        await db.touch_member(GUILD_A, uid)
    # Alice 只抽一天但拿到最高分；Bob 抽三天分數普通
    await draw(db, ALICE, MON, 7)
    for i in range(3):
        await draw(db, BOB, MON + timedelta(days=i), 4)

    top, alice = await db.leaderboard_week(
        MON, SUN, bonus=1, limit=10, user_id=ALICE, guild_id=GUILD_A, min_days=3
    )
    assert [r.user_id for r in top] == [BOB]
    assert top[0].rank == 1 and top[0].days == 3
    assert alice is None
    assert await db.draw_days_between(ALICE, MON, SUN) == 1

    top, _ = await db.leaderboard_week(MON, SUN, bonus=1, limit=10, guild_id=GUILD_A, min_days=1)
    assert [r.user_id for r in top] == [ALICE, BOB]


async def test_forget_guild_removes_members(db):
    await db.touch_member(GUILD_A, ALICE)
    await draw(db, ALICE, MON, 5)
    await db.forget_guild(GUILD_A)
    top, _ = await db.leaderboard_day(MON, bonus=1, limit=10, guild_id=GUILD_A)
    assert top == []
    assert await db.draw_count(ALICE) == 1  # 抽籤紀錄保留


async def test_backfill_from_existing_data(tmp_path):
    """舊版資料庫升級：從 draws.guild_id 補建 guild_members。"""
    path = tmp_path / "old.db"
    first = Database(path)
    await first.connect()
    await draw(first, ALICE, MON, 5, guild_id=GUILD_A)
    await first.conn.execute("DELETE FROM guild_members")
    await first.close()

    second = Database(path)
    await second.connect()
    try:
        top, _ = await second.leaderboard_day(MON, bonus=1, limit=10, guild_id=GUILD_A)
        assert [r.user_id for r in top] == [ALICE]
    finally:
        await second.close()


async def test_leaderboard_uses_this_servers_name(db):
    """在 B 伺服器抽籤時的暱稱，不會出現在 A 伺服器的排行。"""
    await db.touch_member(GUILD_A, ALICE, "Alice in A")
    await db.touch_member(GUILD_B, ALICE, "secret nickname in B")
    await db.record_draw(
        user_id=ALICE, day=MON, display_name="secret nickname in B", level="吉", base_score=4,
        good=[], bad=[], lucky_color="金黃", lucky_color_hex="#F1C40F", lucky_number=7, guild_id=GUILD_B,
    )
    top_a, _ = await db.leaderboard_day(MON, bonus=1, limit=10, guild_id=GUILD_A)
    assert [r.display_name for r in top_a] == ["Alice in A"]
    top_b, _ = await db.leaderboard_day(MON, bonus=1, limit=10, guild_id=GUILD_B)
    assert [r.display_name for r in top_b] == ["secret nickname in B"]

    for i in range(1, 3):
        await draw(db, ALICE, MON + timedelta(days=i), 4)
    week_a, _ = await db.leaderboard_week(MON, SUN, bonus=1, limit=10, guild_id=GUILD_A, min_days=3)
    assert [r.display_name for r in week_a] == ["Alice in A"]


async def test_touch_without_name_keeps_old_name(db):
    await db.touch_member(GUILD_A, ALICE, "Alice")
    await db.touch_member(GUILD_A, ALICE)
    await draw(db, ALICE, MON, 4)
    top, _ = await db.leaderboard_day(MON, bonus=1, limit=10, guild_id=GUILD_A)
    assert top[0].display_name == "Alice"


async def test_old_database_gets_new_column(tmp_path):
    """舊版的 guild_members 沒有 display_name 欄位，啟動時會自動補上。"""
    import sqlite3

    path = tmp_path / "old.db"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE guild_members (guild_id INTEGER NOT NULL, user_id INTEGER NOT NULL,"
            " last_seen TEXT NOT NULL, PRIMARY KEY (guild_id, user_id))"
        )
        conn.execute("INSERT INTO guild_members VALUES (?, ?, ?)", (GUILD_A, ALICE, "x"))

    database = Database(path)
    await database.connect()
    try:
        await database.touch_member(GUILD_A, ALICE, "Alice")
        await draw(database, ALICE, MON, 4)
        top, _ = await database.leaderboard_day(MON, bonus=1, limit=10, guild_id=GUILD_A)
        assert top[0].display_name == "Alice"
    finally:
        await database.close()
