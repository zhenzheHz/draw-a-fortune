"""/抽籤 與連續簽到。"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from core import timeutil
from core.data_loader import GameData
from core.fortune import draw_fortune
from db import DrawRecord

from cogs.achievements import DRAW_TYPES, Achievements

if TYPE_CHECKING:
    from bot import FortuneBot

log = logging.getLogger(__name__)

FALLBACK_COLOR = 0x95A5A6


def build_fortune_embed(
    *,
    user: discord.abc.User,
    record: DrawRecord,
    data: GameData,
    is_new: bool,
    streak: int,
    best_streak: int,
    blessings: int,
    unlocked_text: str = "",
) -> discord.Embed:
    level = data.level_by_name(record.level)
    bonus = blessings * data.rules.bless_bonus
    embed = discord.Embed(
        title=f"{user.display_name} 的今日運勢",
        description=f"# § {record.level} §" + ("" if is_new else "\n-# 今天已經抽過囉，這是你今天的籤"),
        color=level.color if level else FALLBACK_COLOR,
    )
    embed.add_field(
        name="✅ 宜", value="\n".join(f"**{g['name']}**：{g['desc']}" for g in record.good), inline=True
    )
    embed.add_field(
        name="❌ 忌", value="\n".join(f"**{b['name']}**：{b['desc']}" for b in record.bad), inline=True
    )
    # 幸運色、幸運數字、連簽、分數各一行，標題和內容寫在同一行
    score_text = f"**{record.base_score + bonus}** 分"
    if blessings:
        score_text += f"（基礎 {record.base_score} + 祈福 {blessings} 次）"
    info = "\n".join(
        [
            f"🎨 幸運色：**{record.lucky_color}**（`{record.lucky_color_hex}`）",
            f"🔢 幸運數字：**{record.lucky_number}**",
            f"🔥 連續簽到：**{streak}** 天（最佳 {best_streak} 天）",
            f"📊 今日分數：{score_text}",
        ]
    )
    embed.add_field(name="​", value=info, inline=False)
    if unlocked_text:
        embed.add_field(name="🏆 成就解鎖", value=unlocked_text, inline=False)
    embed.set_footer(text=f"{record.draw_date}（Asia/Taipei）")
    embed.set_thumbnail(url=user.display_avatar.url)
    return embed


class Fortune(commands.Cog):
    def __init__(self, bot: FortuneBot) -> None:
        self.bot = bot

    @property
    def achievements(self) -> Achievements:
        cog = self.bot.get_cog("Achievements")
        assert isinstance(cog, Achievements)
        return cog

    @app_commands.command(name="抽籤", description="抽取今日運勢（每天一次，台北時間換日）")
    @app_commands.checks.cooldown(1, 5.0, key=lambda i: i.user.id)
    async def draw(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(thinking=True)
        data = self.bot.data.get()
        db = self.bot.db
        user = interaction.user
        today = timeutil.today()

        record = await db.get_draw(user.id, today)
        is_new = False
        if record is None:
            result = draw_fortune(user.id, today, data)
            record, is_new = await db.record_draw(
                user_id=user.id,
                day=today,
                display_name=user.display_name,
                level=result.level.name,
                base_score=result.level.score,
                good=[{"name": a.name, "desc": a.good} for a in result.good],
                bad=[{"name": a.name, "desc": a.bad} for a in result.bad],
                lucky_color=result.lucky_color.name,
                lucky_color_hex=result.lucky_color.hex,
                lucky_number=result.lucky_number,
                guild_id=interaction.guild_id,
            )
            if is_new:
                log.info("user=%s 抽到 %s（%s）", user.id, record.level, record.draw_date)

        unlocked = await self.achievements.evaluate(user.id, today, DRAW_TYPES) if is_new else []
        streak, best = await db.get_streak(user.id, today)
        blessings = await db.blessings_received_on(user.id, today)

        embed = build_fortune_embed(
            user=user,
            record=record,
            data=data,
            is_new=is_new,
            streak=streak,
            best_streak=best,
            blessings=blessings,
            unlocked_text=Achievements.format_unlocked(unlocked),
        )
        await interaction.followup.send(embed=embed)


async def setup(bot: FortuneBot) -> None:
    await bot.add_cog(Fortune(bot))
