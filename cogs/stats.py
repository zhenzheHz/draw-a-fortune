"""/運勢紀錄 與 /排行。"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

import discord
from discord import app_commands
from discord.ext import commands

from core import timeutil

if TYPE_CHECKING:
    from bot import FortuneBot

def _rank_prefix(rank: int) -> str:
    return f"`#{rank}`"


class Stats(commands.Cog):
    def __init__(self, bot: FortuneBot) -> None:
        self.bot = bot

    @app_commands.command(name="運勢紀錄", description="查看自己本月的抽籤紀錄與統計")
    @app_commands.checks.cooldown(1, 5.0, key=lambda i: i.user.id)
    async def history(self, interaction: discord.Interaction) -> None:
        data = self.bot.data.get()
        db = self.bot.db
        user = interaction.user
        today = timeutil.today()
        start, end = timeutil.month_range(today)

        draws = await db.get_draws_between(user.id, start, end)
        streak, best = await db.get_streak(user.id, today)

        embed = discord.Embed(
            title=f"{user.display_name} 的 {today.year} 年 {today.month} 月運勢紀錄",
            color=discord.Color.blurple(),
        )
        if not draws:
            embed.description = "本月還沒有抽籤紀錄，快用 `/抽籤` 吧！"
        else:
            embed.description = "\n".join(
                f"`{d.draw_date[5:]}` {d.level}" for d in draws
            )
            counts = Counter(d.level for d in draws)
            known = [lv.name for lv in data.levels]
            others = [name for name in counts if name not in known]  # 詞庫改名後的舊等級
            stat_lines = [f"{name}：{counts[name]} 次" for name in known + others if counts[name]]
            embed.add_field(name="等級統計", value="\n".join(stat_lines), inline=True)
            avg = sum(d.base_score for d in draws) / len(draws)
            embed.add_field(
                name="本月概況",
                value=f"抽籤 {len(draws)} 天\n平均基礎分 {avg:.2f}",
                inline=True,
            )
        embed.add_field(name="🔥 連續簽到", value=f"目前 {streak} 天\n最佳 {best} 天", inline=True)
        await interaction.response.send_message(embed=embed)

    @app_commands.command(name="排行", description="本伺服器的今日與本週運勢排行")
    @app_commands.guild_only()
    @app_commands.checks.cooldown(1, 10.0, key=lambda i: i.user.id)
    async def leaderboard(self, interaction: discord.Interaction) -> None:
        data = self.bot.data.get()
        db = self.bot.db
        bonus = data.rules.bless_bonus
        size = data.rules.leaderboard_size
        today = timeutil.today()
        week_start, week_end = timeutil.week_range(today)
        min_days = data.rules.week_min_days
        uid = interaction.user.id
        gid = interaction.guild_id

        day_top, day_me = await db.leaderboard_day(today, bonus, size, uid, guild_id=gid)
        week_top, week_me = await db.leaderboard_week(
            week_start, week_end, bonus, size, uid, guild_id=gid, min_days=min_days
        )

        title = f"{interaction.guild.name} 運勢排行" if interaction.guild else "運勢排行"
        embed = discord.Embed(title=title, color=discord.Color.gold())

        day_lines = [
            f"{_rank_prefix(r.rank)} {discord.utils.escape_markdown(r.display_name)}　{r.level}　**{r.score}** 分"
            for r in day_top
        ]
        if day_me and all(r.user_id != uid for r in day_top):
            day_lines.append(f"…\n`#{day_me.rank}` 你　{day_me.level}　**{day_me.score}** 分")
        embed.add_field(
            name=f"今日（{today.isoformat()}）",
            value="\n".join(day_lines) or "今天還沒有人抽籤。",
            inline=False,
        )

        week_lines = [
            f"{_rank_prefix(r.rank)} {discord.utils.escape_markdown(r.display_name)}　平均 **{r.avg_score:.2f}** 分（{r.days} 天）"
            for r in week_top
        ]
        if week_me and all(r.user_id != uid for r in week_top):
            week_lines.append(
                f"…\n`#{week_me.rank}` 你　平均 **{week_me.avg_score:.2f}** 分（{week_me.days} 天）"
            )
        elif week_me is None:
            my_days = await db.draw_days_between(uid, week_start, week_end)
            if 0 < my_days < min_days:
                week_lines.append(f"-# 你本週抽了 {my_days} 天，再抽 {min_days - my_days} 天就能上榜")
        embed.add_field(
            name=f"本週（{week_start.strftime('%m/%d')}～{week_end.strftime('%m/%d')}）",
            value="\n".join(week_lines) or f"本週還沒有人抽滿 {min_days} 天。",
            inline=False,
        )
        embed.set_footer(
            text=f"分數 = 等級分數 + 當日收到的祈福加分；本週需抽滿 {min_days} 天才上榜，依平均分排序，同分比天數"
        )
        await interaction.response.send_message(embed=embed)


async def setup(bot: FortuneBot) -> None:
    await bot.add_cog(Stats(bot))
