from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

from cogs.achievements import DRAW_TYPES, Achievements
from config import DATA_DIR
from core.data_loader import load_game_data

USER = 7
DAY = date(2026, 12, 1)


def item(name):
    return {"name": name, "desc": "x"}


async def draw(db, day, good=(), bad=(), level="吉", number=7):
    await db.record_draw(
        user_id=USER, day=day, display_name="t", level=level, base_score=4,
        good=[item(n) for n in good], bad=[item(n) for n in bad],
        lucky_color="金黃", lucky_color_hex="#F1C40F", lucky_number=number, guild_id=None,
    )


async def unlocked_on(cog, day):
    return {a.code for a in await cog.evaluate(USER, day, DRAW_TYPES)}


def make_cog(db):
    data = load_game_data(DATA_DIR)
    bot = SimpleNamespace(db=db, data=SimpleNamespace(get=lambda: data))
    return Achievements(bot)  # type: ignore[arg-type]


async def test_activity_count_separates_good_and_bad(db):
    await draw(db, DAY, good=["對拍", "寫 DP"], bad=["讀題"])
    await draw(db, DAY + timedelta(days=1), good=["對拍"], bad=["寫 DP"])
    assert await db.activity_count(USER, "對拍", good=True) == 2
    assert await db.activity_count(USER, "寫 DP", good=True) == 1
    assert await db.activity_count(USER, "寫 DP", good=False) == 1
    assert await db.activity_count(USER, "讀題", good=True) == 0


async def test_good_count_unlocks_at_threshold(db):
    cog = make_cog(db)
    for i in range(3):
        day = DAY + timedelta(days=i * 5)  # 不需要連續
        await draw(db, day, good=["對拍"])
        codes = {a.code for a in await cog.evaluate(USER, day, DRAW_TYPES)}
        assert ("duipai_good_3" in codes) == (i == 2)


async def test_bad_count_unlocks_once(db):
    cog = make_cog(db)
    await draw(db, DAY, bad=["開 long long"])
    first = {a.code for a in await cog.evaluate(USER, DAY, DRAW_TYPES)}
    assert {"longlong_bad", "first_draw"} <= first

    await draw(db, DAY + timedelta(days=1), bad=["開 long long"])
    second = {a.code for a in await cog.evaluate(USER, DAY + timedelta(days=1), DRAW_TYPES)}
    assert "longlong_bad" not in second  # 已解鎖過，不會再通知


async def test_good_does_not_trigger_bad_achievement(db):
    cog = make_cog(db)
    await draw(db, DAY, good=["開 long long"])
    codes = {a.code for a in await cog.evaluate(USER, DAY, DRAW_TYPES)}
    assert "longlong_bad" not in codes


async def test_level_consecutive_requires_consecutive_days(db):
    cog = make_cog(db)
    await draw(db, DAY, level="大吉")
    await draw(db, DAY + timedelta(days=1), level="大吉")
    await draw(db, DAY + timedelta(days=3), level="大吉")  # 中間斷一天
    codes = {a.code for a in await cog.evaluate(USER, DAY + timedelta(days=3), DRAW_TYPES)}
    assert "daikichi_x3" not in codes
    await draw(db, DAY + timedelta(days=4), level="大吉")
    await draw(db, DAY + timedelta(days=5), level="大吉")
    codes = {a.code for a in await cog.evaluate(USER, DAY + timedelta(days=5), DRAW_TYPES)}
    assert "daikichi_x3" in codes


async def test_lucky_number(db):
    cog = make_cog(db)
    await draw(db, DAY, number=86)
    assert "lucky_87" not in await unlocked_on(cog, DAY)
    await draw(db, DAY + timedelta(days=1), number=87)
    assert "lucky_87" in await unlocked_on(cog, DAY + timedelta(days=1))


async def test_combo_needs_level_and_activity_same_day(db):
    cog = make_cog(db)
    # 大吉和「打 Codeforces」在不同天，不算
    await draw(db, DAY, level="大吉")
    await draw(db, DAY + timedelta(days=1), good=["打 Codeforces"])
    assert "combo_cf" not in await unlocked_on(cog, DAY + timedelta(days=1))
    # 「打 Codeforces」在忌，不算
    await draw(db, DAY + timedelta(days=2), level="大吉", bad=["打 Codeforces"])
    assert "combo_cf" not in await unlocked_on(cog, DAY + timedelta(days=2))
    await draw(db, DAY + timedelta(days=3), level="大吉", good=["打 Codeforces"])
    assert "combo_cf" in await unlocked_on(cog, DAY + timedelta(days=3))


async def test_combo_without_level(db):
    cog = make_cog(db)
    await draw(db, DAY, good=["寫程式"], bad=["修 bug"], level="凶")
    assert "combo_bug" in await unlocked_on(cog, DAY)


async def test_level_all(db):
    cog = make_cog(db)
    levels = [lv.name for lv in load_game_data(DATA_DIR).levels]
    for i, lv in enumerate(levels):
        await draw(db, DAY + timedelta(days=i), level=lv)
        codes = await unlocked_on(cog, DAY + timedelta(days=i))
        assert ("level_all" in codes) == (i == len(levels) - 1)


async def test_level_sequence_order_matters(db):
    cog = make_cog(db)
    await draw(db, DAY, level="大凶")
    await draw(db, DAY + timedelta(days=1), level="大吉")
    codes = await unlocked_on(cog, DAY + timedelta(days=1))
    assert "down_then_up" in codes and "up_then_down" not in codes


async def test_level_sequence_requires_consecutive_days(db):
    cog = make_cog(db)
    await draw(db, DAY, level="大吉")
    await draw(db, DAY + timedelta(days=2), level="大凶")
    assert "up_then_down" not in await unlocked_on(cog, DAY + timedelta(days=2))


def test_rare_achievements_have_icons():
    data = load_game_data(DATA_DIR)
    assert any(a.rare for a in data.achievements)
    assert all(a.icon for a in data.achievements)
