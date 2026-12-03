"""讀取並驗證 data/*.json。

DataStore 會比對檔案修改時間，檔案改了下次取用時自動重新載入，不用重啟 bot。
重新載入失敗時保留舊資料並記錄 log。
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

DATA_FILES = ("levels.json", "activities.json", "colors.json", "achievements.json", "rules.json")
ACHIEVEMENT_TYPES = {
    "draw_total",
    "streak",
    "level_count",
    "level_consecutive",
    "bless_given",
    "bless_received",
    "good_count",
    "bad_count",
    "lucky_number",
    "combo",
    "level_all",
    "level_sequence",
}


class DataError(ValueError):
    pass


@dataclass(frozen=True)
class Level:
    name: str
    weight: float
    score: int
    color: int


@dataclass(frozen=True)
class Activity:
    name: str
    good: str | None  # None：只會出現在「忌」
    bad: str | None  # None：只會出現在「宜」


@dataclass(frozen=True)
class LuckyColor:
    name: str
    hex: str


@dataclass(frozen=True)
class AchievementDef:
    code: str
    name: str
    description: str
    type: str
    threshold: int
    level: str | None
    activity: str | None = None
    icon: str = "🏆"
    rare: bool = False  # 稀有成就：/成就 另外分區，未解鎖時不顯示條件
    number: int | None = None  # lucky_number 用
    good: str | None = None  # combo 用：宜裡要有這個項目
    bad: str | None = None  # combo 用：忌裡要有這個項目
    levels: tuple[str, ...] = ()  # level_sequence 用：由舊到新、連續幾天的等級


@dataclass(frozen=True)
class Rules:
    good_min: int
    good_max: int
    bad_min: int
    bad_max: int
    lucky_number_min: int
    lucky_number_max: int
    bless_daily_limit: int
    bless_bonus: int
    leaderboard_size: int
    week_min_days: int


@dataclass(frozen=True)
class GameData:
    levels: tuple[Level, ...]
    activities: tuple[Activity, ...]
    colors: tuple[LuckyColor, ...]
    achievements: tuple[AchievementDef, ...]
    rules: Rules

    def level_by_name(self, name: str) -> Level | None:
        return next((lv for lv in self.levels if lv.name == name), None)


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise DataError(f"找不到 {path.name}") from exc
    except json.JSONDecodeError as exc:
        raise DataError(f"{path.name} 不是合法 JSON：{exc}") from exc


def _parse_hex(value: str, where: str) -> int:
    try:
        text = value.lstrip("#")
        if len(text) != 6:
            raise ValueError
        return int(text, 16)
    except (ValueError, AttributeError) as exc:
        raise DataError(f"{where} 的顏色 {value!r} 必須是 #RRGGBB") from exc


def _unique(names: list[str], where: str) -> None:
    seen: set[str] = set()
    for name in names:
        if name in seen:
            raise DataError(f"{where} 有重複名稱：{name}")
        seen.add(name)


def load_game_data(data_dir: Path) -> GameData:
    levels = tuple(
        Level(
            name=str(item["name"]),
            weight=float(item["weight"]),
            score=int(item["score"]),
            color=_parse_hex(item["color"], f"levels.json/{item.get('name')}"),
        )
        for item in _read(data_dir / "levels.json")
    )
    if not levels:
        raise DataError("levels.json 至少要有一個等級")
    if any(lv.weight <= 0 for lv in levels):
        raise DataError("levels.json 的 weight 必須大於 0")
    _unique([lv.name for lv in levels], "levels.json")

    activities = tuple(
        Activity(
            name=str(a["name"]),
            good=str(a["good"]) if a.get("good") else None,
            bad=str(a["bad"]) if a.get("bad") else None,
        )
        for a in _read(data_dir / "activities.json")
    )
    _unique([a.name for a in activities], "activities.json")
    for a in activities:
        if a.good is None and a.bad is None:
            raise DataError(f"activities.json/{a.name} 的 good 和 bad 至少要有一個")

    colors = tuple(
        LuckyColor(name=str(c["name"]), hex=str(c["hex"])) for c in _read(data_dir / "colors.json")
    )
    if not colors:
        raise DataError("colors.json 至少要有一個顏色")
    for c in colors:
        _parse_hex(c.hex, f"colors.json/{c.name}")

    raw_rules = _read(data_dir / "rules.json")
    draw = raw_rules["draw"]
    bless = raw_rules["blessing"]
    rules = Rules(
        good_min=int(draw["good_min"]),
        good_max=int(draw["good_max"]),
        bad_min=int(draw["bad_min"]),
        bad_max=int(draw["bad_max"]),
        lucky_number_min=int(draw["lucky_number_min"]),
        lucky_number_max=int(draw["lucky_number_max"]),
        bless_daily_limit=int(bless["daily_limit"]),
        bless_bonus=int(bless["bonus_per_blessing"]),
        leaderboard_size=int(raw_rules.get("leaderboard", {}).get("size", 10)),
        week_min_days=int(raw_rules.get("leaderboard", {}).get("week_min_days", 3)),
    )
    if not 1 <= rules.week_min_days <= 7:
        raise DataError("rules.json 的 leaderboard.week_min_days 要在 1～7 之間")
    if not (0 < rules.good_min <= rules.good_max and 0 < rules.bad_min <= rules.bad_max):
        raise DataError("rules.json 的宜忌數量範圍不合理")
    if rules.lucky_number_min > rules.lucky_number_max:
        raise DataError("rules.json 的幸運數字範圍不合理")
    n_good_pool = sum(a.good is not None for a in activities)
    n_bad_pool = sum(a.bad is not None for a in activities)
    if n_good_pool < rules.good_max:
        raise DataError(f"activities.json 至少需要 {rules.good_max} 條有 good 的項目")
    # 宜先抽，最壞情況會用掉 good_max 條同時有 bad 的項目
    if n_bad_pool < rules.good_max + rules.bad_max:
        raise DataError(
            f"activities.json 至少需要 {rules.good_max + rules.bad_max} 條有 bad 的項目（宜忌不可重複）"
        )

    achievements: list[AchievementDef] = []
    level_names = {lv.name for lv in levels}
    activity_by_name = {a.name: a for a in activities}

    def check_activity(code: str, name: object, side: str) -> None:
        target = activity_by_name.get(name)  # type: ignore[arg-type]
        if target is None:
            raise DataError(f"achievements.json/{code} 的 {side} 項目 {name!r} 不在 activities.json 裡")
        if (target.good if side == "good" else target.bad) is None:
            raise DataError(f"achievements.json/{code} 的 {name!r} 不會出現在{'宜' if side == 'good' else '忌'}，永遠無法解鎖")

    def check_level(code: str, name: object) -> None:
        if name not in level_names:
            raise DataError(f"achievements.json/{code} 的 level {name!r} 不在 levels.json 裡")

    for code, a in _read(data_dir / "achievements.json").items():
        kind = a["type"]
        if kind not in ACHIEVEMENT_TYPES:
            raise DataError(f"achievements.json/{code} 的 type 不支援：{kind}")
        level, activity = a.get("level"), a.get("activity")
        good, bad = a.get("good"), a.get("bad")
        seq = tuple(a.get("levels", ()))
        number = a.get("number")
        match kind:
            case "level_count" | "level_consecutive":
                check_level(code, level)
            case "good_count" | "bad_count":
                check_activity(code, activity, "good" if kind == "good_count" else "bad")
            case "lucky_number":
                if not isinstance(number, int) or not (
                    rules.lucky_number_min <= number <= rules.lucky_number_max
                ):
                    raise DataError(f"achievements.json/{code} 的 number 不在幸運數字範圍內")
            case "combo":
                if level is None and good is None and bad is None:
                    raise DataError(f"achievements.json/{code} 的 combo 至少要指定 level、good、bad 其中一個")
                if level is not None:
                    check_level(code, level)
                if good is not None:
                    check_activity(code, good, "good")
                if bad is not None:
                    check_activity(code, bad, "bad")
                if good is not None and good == bad:
                    raise DataError(f"achievements.json/{code} 的 good 和 bad 不能相同（宜忌不會重複）")
            case "level_sequence":
                if len(seq) < 2:
                    raise DataError(f"achievements.json/{code} 的 levels 至少要兩個")
                for name in seq:
                    check_level(code, name)
        achievements.append(
            AchievementDef(
                code=code,
                name=str(a["name"]),
                description=str(a["description"]),
                type=kind,
                threshold=int(a.get("threshold", 1)),
                level=level,
                activity=activity,
                icon=str(a.get("icon", "🏆")),
                rare=bool(a.get("rare", False)),
                number=number,
                good=good,
                bad=bad,
                levels=seq,
            )
        )

    return GameData(
        levels=levels,
        activities=activities,
        colors=colors,
        achievements=tuple(achievements),
        rules=rules,
    )


class DataStore:
    """快取 GameData，檔案變動時自動重新載入。"""

    def __init__(self, data_dir: Path) -> None:
        self.data_dir = data_dir
        self._data: GameData | None = None
        self._mtimes: tuple[int, ...] | None = None

    def _current_mtimes(self) -> tuple[int, ...]:
        result = []
        for name in DATA_FILES:
            try:
                result.append((self.data_dir / name).stat().st_mtime_ns)
            except FileNotFoundError:
                result.append(-1)
        return tuple(result)

    def get(self) -> GameData:
        mtimes = self._current_mtimes()
        if self._data is not None and mtimes == self._mtimes:
            return self._data
        try:
            data = load_game_data(self.data_dir)
        except (DataError, KeyError, TypeError, ValueError):
            if self._data is None:
                raise
            log.exception("重新載入 data/*.json 失敗，繼續使用舊資料")
            self._mtimes = mtimes  # 避免每次呼叫都重試、洗版 log
            return self._data
        if self._data is not None:
            log.info("data/*.json 已重新載入")
        self._data, self._mtimes = data, mtimes
        return data
