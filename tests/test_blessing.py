from __future__ import annotations

from datetime import date, timedelta

GIVER, ALICE, BOB, CAROL, DAVE = 1, 2, 3, 4, 5
DAY = date(2026, 12, 3)
LIMIT = 3


async def bless(db, giver, receiver, day=DAY):
    return await db.try_bless(giver_id=giver, receiver_id=receiver, day=day, daily_limit=LIMIT)


async def test_daily_limit_is_three(db):
    for i, target in enumerate((ALICE, BOB, CAROL), start=1):
        result = await bless(db, GIVER, target)
        assert result.status == "ok"
        assert result.used == i

    fourth = await bless(db, GIVER, DAVE)
    assert fourth.status == "limit"
    assert await db.blessings_given_on(GIVER, DAY) == 3
    assert await db.blessings_received_on(DAVE, DAY) == 0


async def test_can_bless_same_person_multiple_times_within_limit(db):
    for _ in range(3):
        assert (await bless(db, GIVER, ALICE)).status == "ok"
    assert (await bless(db, GIVER, ALICE)).status == "limit"
    assert await db.blessings_received_on(ALICE, DAY) == 3


async def test_cannot_bless_self_and_does_not_consume_quota(db):
    result = await bless(db, GIVER, GIVER)
    assert result.status == "self"
    assert await db.blessings_given_on(GIVER, DAY) == 0
    assert (await bless(db, GIVER, ALICE)).used == 1


async def test_limit_resets_next_day(db):
    for _ in range(3):
        await bless(db, GIVER, ALICE)
    assert (await bless(db, GIVER, ALICE)).status == "limit"
    assert (await bless(db, GIVER, ALICE, DAY + timedelta(days=1))).status == "ok"


async def test_limit_is_per_giver(db):
    for _ in range(3):
        await bless(db, GIVER, ALICE)
    assert (await bless(db, BOB, ALICE)).status == "ok"


async def test_blessing_adds_to_daily_score_and_leaderboard(db):
    for uid, level, score in ((ALICE, "吉", 4), (BOB, "中吉", 6)):
        await db.record_draw(
            user_id=uid, day=DAY, display_name=f"user{uid}", level=level, base_score=score,
            good=[], bad=[], lucky_color="金黃", lucky_color_hex="#F1C40F", lucky_number=7, guild_id=None,
        )
    assert await db.daily_score(ALICE, DAY, bonus=1) == 4

    for _ in range(3):
        await bless(db, GIVER, ALICE)
    assert await db.daily_score(ALICE, DAY, bonus=1) == 7

    top, mine = await db.leaderboard_day(DAY, bonus=1, limit=10, user_id=BOB)
    assert [(r.user_id, r.score) for r in top] == [(ALICE, 7), (BOB, 6)]
    assert mine is not None and mine.rank == 2
