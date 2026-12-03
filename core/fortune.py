"""抽籤純邏輯：不碰 Discord、不碰資料庫。

同一個 user_id 在同一天（台北日期）一定得到同樣結果；種子用 hashlib，
不受 PYTHONHASHSEED 影響，重啟 bot 結果也不變。
"""

from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from datetime import date

from core.data_loader import Activity, GameData, Level, LuckyColor


@dataclass(frozen=True)
class FortuneResult:
    level: Level
    good: tuple[Activity, ...]
    bad: tuple[Activity, ...]
    lucky_color: LuckyColor
    lucky_number: int


def make_seed(user_id: int, day: date) -> int:
    digest = hashlib.sha256(f"{user_id}:{day.isoformat()}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


def draw_fortune(user_id: int, day: date, data: GameData) -> FortuneResult:
    rng = random.Random(make_seed(user_id, day))
    rules = data.rules

    # 抽取順序固定，改順序會改變所有人的結果
    level = rng.choices(data.levels, weights=[lv.weight for lv in data.levels], k=1)[0]
    n_good = rng.randint(rules.good_min, rules.good_max)
    n_bad = rng.randint(rules.bad_min, rules.bad_max)
    # 先抽宜，再從剩下的項目抽忌，保證宜忌互斥；只有 good 或只有 bad 的項目只會出現在那一邊
    good = rng.sample([a for a in data.activities if a.good is not None], n_good)
    bad_pool = [a for a in data.activities if a.bad is not None and a not in good]
    bad = rng.sample(bad_pool, n_bad)
    lucky_color = rng.choice(data.colors)
    lucky_number = rng.randint(rules.lucky_number_min, rules.lucky_number_max)

    return FortuneResult(
        level=level,
        good=tuple(good),
        bad=tuple(bad),
        lucky_color=lucky_color,
        lucky_number=lucky_number,
    )
