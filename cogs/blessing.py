"""/祈福 @某人：替對方今日運勢加分。"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from core import timeutil

from cogs.achievements import BLESS_GIVEN_TYPES, BLESS_RECEIVED_TYPES, Achievements

if TYPE_CHECKING:
    from bot import FortuneBot

log = logging.getLogger(__name__)


class Blessing(commands.Cog):
    def __init__(self, bot: FortuneBot) -> None:
        self.bot = bot

    @app_commands.command(name="祈福", description="替別人的今日運勢加分（每天限 3 次）")
    @app_commands.rename(target="對象")
    @app_commands.describe(target="要替誰祈福")
    @app_commands.checks.cooldown(1, 5.0, key=lambda i: i.user.id)
    async def bless(self, interaction: discord.Interaction, target: discord.User) -> None:
        if target.bot:
            await interaction.response.send_message("機器人不需要祈福啦。", ephemeral=True)
            return

        data = self.bot.data.get()
        rules = data.rules
        db = self.bot.db
        giver = interaction.user
        today = timeutil.today()

        result = await db.try_bless(
            giver_id=giver.id,
            receiver_id=target.id,
            day=today,
            daily_limit=rules.bless_daily_limit,
            guild_id=interaction.guild_id,
        )
        if result.status == "self":
            await interaction.response.send_message("不能替自己祈福喔。", ephemeral=True)
            return
        if result.status == "limit":
            await interaction.response.send_message(
                f"你今天的 {rules.bless_daily_limit} 次祈福已經用完了，明天再來吧。", ephemeral=True
            )
            return

        log.info("user=%s 祈福 user=%s", giver.id, target.id)
        if interaction.guild_id is not None and isinstance(target, discord.Member):
            await db.touch_member(interaction.guild_id, target.id, target.display_name)
        remaining = rules.bless_daily_limit - result.used
        # 名稱是使用者自訂的，放進一般訊息前要跳脫 markdown，避免被塞偽裝連結或格式
        target_name = discord.utils.escape_markdown(target.display_name)
        lines = [
            f"{giver.mention} 為 {target.mention} 祈福！今日運勢 **+{rules.bless_bonus}**",
            f"-# {target_name} 今天已收到 {result.received_today} 次祈福；你今天還剩 {remaining} 次。",
        ]
        if await db.get_draw(target.id, today) is None:
            lines.append(f"-# {target_name} 今天還沒抽籤，抽籤後加分就會計入排行。")

        ach: Achievements | None = self.bot.get_cog("Achievements")  # type: ignore[assignment]
        if ach is not None:
            given = await ach.evaluate(giver.id, today, BLESS_GIVEN_TYPES)
            received = await ach.evaluate(target.id, today, BLESS_RECEIVED_TYPES)
            if given:
                lines.append(f"🏆 {giver.mention} 解鎖成就：\n" + Achievements.format_unlocked(given))
            if received:
                lines.append(f"🏆 {target.mention} 解鎖成就：\n" + Achievements.format_unlocked(received))

        await interaction.response.send_message(
            "\n".join(lines),
            allowed_mentions=discord.AllowedMentions(users=[target], everyone=False, roles=False),
        )


async def setup(bot: FortuneBot) -> None:
    await bot.add_cog(Blessing(bot))
