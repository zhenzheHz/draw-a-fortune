from __future__ import annotations

from datetime import date, timedelta

USER = 42
DAY = date(2026, 12, 1)


async def draw(db, day, level="吉", score=4):
    return await db.record_draw(
        user_id=USER, day=day, display_name="tester", level=level, base_score=score,
        good=[{"name": "寫程式", "desc": "x"}], bad=[{"name": "熬夜", "desc": "y"}],
        lucky_color="金黃", lucky_color_hex="#F1C40F", lucky_number=7, guild_id=None,
    )


async def test_streak_increments_on_consecutive_days(db):
    for i in range(3):
        record, created = await draw(db, DAY + timedelta(days=i))
        assert created
        assert record.streak == i + 1
    assert await db.get_streak(USER, DAY + timedelta(days=2)) == (3, 3)


async def test_streak_resets_after_gap(db):
    await draw(db, DAY)
    await draw(db, DAY + timedelta(days=1))
    # 隔天沒抽：還沒抽之前就顯示 0
    assert await db.get_streak(USER, DAY + timedelta(days=3)) == (0, 2)
    record, _ = await draw(db, DAY + timedelta(days=3))
    assert record.streak == 1
    assert await db.get_streak(USER, DAY + timedelta(days=3)) == (1, 2)


async def test_same_day_draw_is_not_duplicated(db):
    first, created1 = await draw(db, DAY, level="大吉", score=7)
    second, created2 = await draw(db, DAY, level="大凶", score=1)
    assert created1 and not created2
    assert second.level == "大吉"
    assert await db.draw_count(USER) == 1
