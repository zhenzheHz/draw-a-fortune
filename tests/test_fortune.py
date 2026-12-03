from __future__ import annotations

import os
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone

from config import BASE_DIR, DATA_DIR
from core import timeutil
from core.data_loader import load_game_data
from core.fortune import draw_fortune, make_seed

DATA = load_game_data(DATA_DIR)
USER = 123456789012345678
DAY = date(2026, 12, 3)


def as_tuple(result):
    return (
        result.level.name,
        tuple(a.name for a in result.good),
        tuple(a.name for a in result.bad),
        result.lucky_color.name,
        result.lucky_number,
    )


def test_same_user_same_day_is_consistent():
    first = as_tuple(draw_fortune(USER, DAY, DATA))
    for _ in range(20):
        assert as_tuple(draw_fortune(USER, DAY, DATA)) == first


def test_consistent_across_processes_with_different_hash_seed():
    """證明沒有用到內建 hash()：不同 PYTHONHASHSEED 的行程得到同樣結果。"""
    code = (
        "from datetime import date;"
        "from config import DATA_DIR;"
        "from core.data_loader import load_game_data;"
        "from core.fortune import draw_fortune;"
        f"r = draw_fortune({USER}, date(2026, 12, 3), load_game_data(DATA_DIR));"
        "print(r.level.name, [a.name for a in r.good], [a.name for a in r.bad], r.lucky_color.name, r.lucky_number)"
    )
    outputs = set()
    for hash_seed in ("0", "1", "12345"):
        env = {**os.environ, "PYTHONHASHSEED": hash_seed}
        proc = subprocess.run(
            [sys.executable, "-c", code], cwd=BASE_DIR, env=env, capture_output=True, text=True, check=True
        )
        outputs.add(proc.stdout)
    assert len(outputs) == 1


def test_day_change_changes_result():
    today = as_tuple(draw_fortune(USER, DAY, DATA))
    tomorrow = as_tuple(draw_fortune(USER, DAY + timedelta(days=1), DATA))
    assert make_seed(USER, DAY) != make_seed(USER, DAY + timedelta(days=1))
    assert today != tomorrow

    month = {as_tuple(draw_fortune(USER, DAY + timedelta(days=i), DATA)) for i in range(30)}
    assert len(month) == 30  # 30 天各不相同


def test_different_users_differ():
    assert as_tuple(draw_fortune(USER, DAY, DATA)) != as_tuple(draw_fortune(USER + 1, DAY, DATA))


def test_taipei_day_boundary():
    """台北時間午夜換日：UTC 15:59 仍是前一天，UTC 16:00 就是隔天。"""
    before = datetime(2026, 12, 3, 15, 59, 59, tzinfo=timezone.utc)
    after = datetime(2026, 12, 3, 16, 0, 0, tzinfo=timezone.utc)
    assert timeutil.today(before) == date(2026, 12, 3)
    assert timeutil.today(after) == date(2026, 12, 4)
    assert as_tuple(draw_fortune(USER, timeutil.today(before), DATA)) != as_tuple(
        draw_fortune(USER, timeutil.today(after), DATA)
    )


def test_good_and_bad_counts_unique_and_disjoint():
    rules = DATA.rules
    for uid in range(200):
        for offset in range(5):
            r = draw_fortune(uid, DAY + timedelta(days=offset), DATA)
            good = [a.name for a in r.good]
            bad = [a.name for a in r.bad]
            assert rules.good_min <= len(good) <= rules.good_max
            assert rules.bad_min <= len(bad) <= rules.bad_max
            assert len(set(good)) == len(good)
            assert len(set(bad)) == len(bad)
            assert not set(good) & set(bad)
            assert rules.lucky_number_min <= r.lucky_number <= rules.lucky_number_max


def test_every_level_can_appear():
    seen = {draw_fortune(uid, DAY, DATA).level.name for uid in range(2000)}
    assert seen == {lv.name for lv in DATA.levels}


def test_one_sided_activities_stay_on_their_side():
    """只有 bad 的項目（例如「去交大面試」）只會出現在忌；只有 good 的只會出現在宜。"""
    bad_only = {a.name for a in DATA.activities if a.good is None}
    good_only = {a.name for a in DATA.activities if a.bad is None}
    assert "去交大面試" in bad_only
    seen_in_bad = set()
    for uid in range(3000):
        r = draw_fortune(uid, DAY, DATA)
        assert not {a.name for a in r.good} & bad_only
        assert not {a.name for a in r.bad} & good_only
        seen_in_bad |= {a.name for a in r.bad}
    assert bad_only <= seen_in_bad  # 確實抽得到
