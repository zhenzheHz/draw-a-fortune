"""成就：判定邏輯（供其他 cog 呼叫）與 /成就 指令。

成就的名稱、描述、條件都在 data/achievements.json，支援的 type：
- draw_total        累計抽籤 >= threshold
- streak            目前連續簽到 >= threshold
- level_count       抽到 level 的累計次數 >= threshold
- level_consecutive 連續 threshold 天（到今天為止）都抽到 level
- bless_given       累計替別人祈福 >= threshold
- bless_received    累計收到祈福 >= threshold
- good_count        activity 出現在「宜」的累計天數 >= threshold
- bad_count         activity 出現在「忌」的累計天數 >= threshold
- lucky_number      抽到幸運數字 number 的累計次數 >= threshold
- combo             同一天同時抽到 level、宜有 good、忌有 bad（沒寫的不限），累計 >= threshold
- level_all         levels.json 的每個等級都抽到過
- level_sequence    到今天為止連續幾天，依序抽到 levels（由舊到新）

另外可設定 icon（顯示用 emoji）與 rare（稀有成就，未解鎖時隱藏條件）。
"""

from __future__ import annotations

import logging
from datetime import date, timedelta
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from core import timeutil
from core.data_loader import AchievementDef

if TYPE_CHECKING:
    from bot import FortuneBot

log = logging.getLogger(__name__)

DRAW_TYPES = frozenset(
    {
        "draw_total",
        "streak",
        "level_count",
        "level_consecutive",
        "good_count",
        "bad_count",
        "lucky_number",
        "combo",
        "level_all",
        "level_sequence",
    }
)
BLESS_GIVEN_TYPES = frozenset({"bless_given"})
BLESS_RECEIVED_TYPES = frozenset({"bless_received"})


class Achievements(commands.Cog):
    def __init__(self, bot: FortuneBot) -> None:
        self.bot = bot

    async def evaluate(self, user_id: int, today: date, types: frozenset[str]) -> list[AchievementDef]:
        """檢查指定類型的成就，回傳這次新解鎖的成就。失敗只記 log，不影響主流程。"""
        try:
            return await self._evaluate(user_id, today, types)
        except Exception:
            log.exception("成就判定失敗 user=%s", user_id)
            return []

    async def _evaluate(self, user_id: int, today: date, types: frozenset[str]) -> list[AchievementDef]:
        db = self.bot.db
        defs = [a for a in self.bot.data.get().achievements if a.type in types]
        if not defs:
            return []
        owned = await db.get_achievements(user_id)
        unlocked: list[AchievementDef] = []
        for a in defs:
            if a.code in owned:
                continue
            if await self._check(a, user_id, today) and await db.unlock_achievement(user_id, a.code):
                log.info("user=%s 解鎖成就 %s", user_id, a.code)
                unlocked.append(a)
        return unlocked

    async def _check(self, a: AchievementDef, user_id: int, today: date) -> bool:
        db = self.bot.db
        match a.type:
            case "draw_total":
                return await db.draw_count(user_id) >= a.threshold
            case "streak":
                current, _ = await db.get_streak(user_id, today)
                return current >= a.threshold
            case "level_count":
                return await db.level_count(user_id, a.level) >= a.threshold
            case "level_consecutive":
                return await self._matches_sequence(user_id, today, (a.level,) * a.threshold)
            case "level_sequence":
                return await self._matches_sequence(user_id, today, a.levels)
            case "bless_given":
                return await db.total_blessings_given(user_id) >= a.threshold
            case "bless_received":
                return await db.total_blessings_received(user_id) >= a.threshold
            case "good_count" | "bad_count":
                count = await db.activity_count(user_id, a.activity, good=a.type == "good_count")
                return count >= a.threshold
            case "lucky_number":
                return await db.lucky_number_count(user_id, a.number) >= a.threshold
            case "combo":
                count = await db.combo_count(user_id, level=a.level, good=a.good, bad=a.bad)
                return count >= a.threshold
            case "level_all":
                all_levels = {lv.name for lv in self.bot.data.get().levels}
                return all_levels <= await db.distinct_levels(user_id)
        return False

    async def _matches_sequence(self, user_id: int, today: date, levels: tuple[str, ...]) -> bool:
        """到今天為止連續 len(levels) 天都有抽，且等級由舊到新依序等於 levels。"""
        n = len(levels)
        recent = await self.bot.db.recent_draws(user_id, n)  # 新到舊
        if len(recent) < n:
            return False
        expected = [(today - timedelta(days=i)).isoformat() for i in range(n)]
        return [d.draw_date for d in recent] == expected and [d.level for d in reversed(recent)] == list(levels)

    @staticmethod
    def format_unlocked(achievements: list[AchievementDef]) -> str:
        return "\n".join(
            f"{a.icon} **{a.name}**{'（稀有）' if a.rare else ''}：{a.description}" for a in achievements
        )

    @app_commands.command(name="成就", description="查看自己的成就")
    @app_commands.checks.cooldown(1, 5.0, key=lambda i: i.user.id)
    async def show(self, interaction: discord.Interaction) -> None:
        data = self.bot.data.get()
        owned = await self.bot.db.get_achievements(interaction.user.id)

        def line(a: AchievementDef) -> str:
            if a.code in owned:
                return f"{a.icon} **{a.name}** — {a.description}（{owned[a.code][:10]}）"
            if a.rare:
                return f"🔒 {a.name} — ？？？"
            return f"🔒 {a.name} — {a.description}"

        normal = [line(a) for a in data.achievements if not a.rare]
        rare = [line(a) for a in data.achievements if a.rare]
        embed = discord.Embed(
            title=f"🏆 {interaction.user.display_name} 的成就",
            description="\n".join(normal) or "目前沒有任何成就設定。",
            color=discord.Color.gold(),
        )
        if rare:
            embed.add_field(name="💎 稀有成就", value="\n".join(rare), inline=False)
        known = {a.code for a in data.achievements}
        embed.set_footer(text=f"已解鎖 {len(known & owned.keys())} / {len(data.achievements)}")
        await interaction.response.send_message(embed=embed, ephemeral=True)


async def setup(bot: FortuneBot) -> None:
    await bot.add_cog(Achievements(bot))
