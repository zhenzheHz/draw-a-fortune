"""Discord 每日運勢 bot 進入點。"""

from __future__ import annotations

import asyncio
import logging
import logging.handlers
import sys

import discord
from discord import app_commands
from discord.ext import commands

from config import DATA_DIR, Settings, load_settings
from core.data_loader import DataStore
from db import Database

log = logging.getLogger("fortune")

EXTENSIONS = (
    "cogs.achievements",  # 先載入，其他 cog 會呼叫它
    "cogs.fortune",
    "cogs.stats",
    "cogs.blessing",
)


def setup_logging(settings: Settings) -> None:
    settings.log_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    file_handler = logging.handlers.RotatingFileHandler(
        settings.log_dir / "bot.log", maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(fmt)
    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(fmt)

    root = logging.getLogger()
    root.setLevel(settings.log_level)
    root.addHandler(file_handler)
    root.addHandler(stream_handler)
    logging.getLogger("discord.http").setLevel(logging.WARNING)


class FortuneTree(app_commands.CommandTree):
    """每個指令執行前，記錄使用者屬於這個伺服器（排行只列本伺服器成員）。"""

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.guild_id is not None:
            try:
                await self.client.db.touch_member(  # type: ignore[attr-defined]
                    interaction.guild_id, interaction.user.id, interaction.user.display_name
                )
            except Exception:
                log.exception("記錄伺服器成員失敗 guild=%s user=%s", interaction.guild_id, interaction.user.id)
        return True


class FortuneBot(commands.Bot):
    def __init__(self, settings: Settings) -> None:
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=discord.Intents.default(),
            tree_cls=FortuneTree,
        )
        self.settings = settings
        self.db = Database(settings.db_path)
        self.data = DataStore(DATA_DIR)

    async def setup_hook(self) -> None:
        self.data.get()  # 詞庫有誤時啟動就失敗，不要等到有人抽籤
        await self.db.connect()
        for ext in EXTENSIONS:
            await self.load_extension(ext)
        self.tree.on_error = self.on_app_command_error

        if self.settings.guild_id:
            guild = discord.Object(id=self.settings.guild_id)
            self.tree.copy_global_to(guild=guild)
            synced = await self.tree.sync(guild=guild)
            log.info("已同步 %d 個指令到伺服器 %s（開發模式）", len(synced), self.settings.guild_id)
        else:
            synced = await self.tree.sync()
            log.info("已全域同步 %d 個指令（最多可能要一小時才會出現）", len(synced))

    async def on_ready(self) -> None:
        log.info("已登入為 %s（id=%s），伺服器數：%d", self.user, self.user.id, len(self.guilds))

    async def on_guild_remove(self, guild: discord.Guild) -> None:
        log.info("已離開伺服器 %s，清除成員名單", guild.id)
        await self.db.forget_guild(guild.id)

    async def close(self) -> None:
        await super().close()
        await self.db.close()

    async def on_app_command_error(
        self, interaction: discord.Interaction, error: app_commands.AppCommandError
    ) -> None:
        command = interaction.command.qualified_name if interaction.command else "?"
        if isinstance(error, app_commands.CommandOnCooldown):
            message = f"指令冷卻中，請 {error.retry_after:.1f} 秒後再試。"
        elif isinstance(error, app_commands.NoPrivateMessage):
            message = "這個指令只能在伺服器裡使用。"
        elif isinstance(error, app_commands.CheckFailure):
            message = "你目前無法使用這個指令。"
        else:
            original = getattr(error, "original", error)
            log.error(
                "指令 /%s 發生錯誤（user=%s, guild=%s）",
                command,
                interaction.user.id,
                interaction.guild_id,
                exc_info=original,
            )
            message = "發生了一點錯誤，請稍後再試。"

        try:
            if interaction.response.is_done():
                await interaction.followup.send(message, ephemeral=True)
            else:
                await interaction.response.send_message(message, ephemeral=True)
        except discord.HTTPException:
            log.warning("無法回覆錯誤訊息給 user=%s", interaction.user.id)


async def main() -> None:
    settings = load_settings()
    setup_logging(settings)
    bot = FortuneBot(settings)
    async with bot:
        await bot.start(settings.token)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
    except RuntimeError as exc:
        print(f"啟動失敗：{exc}", file=sys.stderr)
        sys.exit(1)
