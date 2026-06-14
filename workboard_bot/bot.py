from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timezone

import discord
from discord import app_commands
from discord.ext import commands, tasks

from .config import BotConfig, load_config
from .github_client import GitHubIssueClient
from .render import RenderedBoard, render_board
from .state import WorkboardState

LOGGER = logging.getLogger(__name__)


class WorkboardBot(commands.Bot):
    def __init__(self, config: BotConfig) -> None:
        intents = discord.Intents.default()
        super().__init__(command_prefix="!", intents=intents)
        self.config = config
        self.github = GitHubIssueClient(config.github_token, config.github_api_version)
        self.state = WorkboardState(config.state_db_path)

    async def setup_hook(self) -> None:
        await self.add_cog(WorkboardCog(self))
        self.add_view(WorkboardView(self))
        if self.config.discord_guild_id is not None:
            guild = discord.Object(id=self.config.discord_guild_id)
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
            LOGGER.info("Synced commands to guild %s", self.config.discord_guild_id)
        else:
            await self.tree.sync()
            LOGGER.info("Synced global commands")

        if self.config.refresh_minutes > 0:
            self.refresh_saved_dashboard.change_interval(minutes=self.config.refresh_minutes)
            self.refresh_saved_dashboard.start()

    async def close(self) -> None:
        if self.refresh_saved_dashboard.is_running():
            self.refresh_saved_dashboard.cancel()
        await self.github.close()
        await super().close()

    async def build_board(self) -> RenderedBoard:
        result = await self.github.fetch_open_issue_result(
            repos=self.config.repos,
            include_pull_requests=self.config.include_pull_requests,
        )
        return render_board(result.issues, self.config, now=datetime.now(timezone.utc), failures=result.failures)

    async def publish_or_update(self, channel: discord.abc.Messageable, replace: bool = False) -> discord.Message:
        board = await self.build_board()
        embed = _to_discord_embed(board)
        record = None if replace else self.state.load_dashboard()
        if record is not None:
            try:
                existing_channel = await self.fetch_channel(record.channel_id)
                if isinstance(existing_channel, discord.abc.Messageable):
                    message = await existing_channel.fetch_message(record.message_id)  # type: ignore[attr-defined]
                    await message.edit(embed=embed, view=WorkboardView(self))
                    self.state.save_dashboard(channel_id=message.channel.id, message_id=message.id)
                    return message
            except (discord.NotFound, discord.Forbidden, discord.HTTPException):
                LOGGER.warning("Saved dashboard message could not be edited; publishing a new one.")

        message = await channel.send(embed=embed, view=WorkboardView(self))
        self.state.save_dashboard(channel_id=message.channel.id, message_id=message.id)
        return message

    async def refresh_existing(self) -> discord.Message:
        record = self.state.load_dashboard()
        if record is None:
            raise RuntimeError("No saved workboard message. Run /workboard publish first.")
        channel = await self.fetch_channel(record.channel_id)
        if not isinstance(channel, discord.abc.Messageable):
            raise RuntimeError("Saved workboard channel is not messageable.")
        board = await self.build_board()
        embed = _to_discord_embed(board)
        try:
            message = await channel.fetch_message(record.message_id)  # type: ignore[attr-defined]
            await message.edit(embed=embed, view=WorkboardView(self))
        except (discord.NotFound, discord.Forbidden, discord.HTTPException):
            LOGGER.warning("Saved dashboard message could not be refreshed; publishing a replacement.")
            message = await channel.send(embed=embed, view=WorkboardView(self))
        self.state.save_dashboard(channel_id=message.channel.id, message_id=message.id)
        return message

    @tasks.loop(minutes=15)
    async def refresh_saved_dashboard(self) -> None:
        await self.wait_until_ready()
        if self.state.load_dashboard() is None:
            return
        try:
            message = await self.refresh_existing()
            LOGGER.info("Refreshed workboard message %s", message.id)
        except Exception:
            LOGGER.exception("Failed to refresh saved workboard")


class WorkboardView(discord.ui.View):
    def __init__(self, bot: WorkboardBot) -> None:
        super().__init__(timeout=None)
        self.bot = bot

    @discord.ui.button(label="Refresh", style=discord.ButtonStyle.primary, custom_id="workboard:refresh")
    async def refresh_button(self, interaction: discord.Interaction, _button: discord.ui.Button) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            message = await self.bot.refresh_existing()
        except Exception as exc:
            LOGGER.exception("Refresh button failed")
            await interaction.followup.send(f"Refresh failed: {exc}", ephemeral=True)
            return
        await interaction.followup.send(f"Workboard refreshed: {message.jump_url}", ephemeral=True)


class WorkboardCog(commands.Cog):
    workboard = app_commands.Group(name="workboard", description="Manage the GitHub issue workboard")

    def __init__(self, bot: WorkboardBot) -> None:
        self.bot = bot

    @workboard.command(name="publish", description="Publish or update the workboard in this channel")
    @app_commands.describe(replace="Create a new dashboard message instead of editing the saved one")
    async def publish(self, interaction: discord.Interaction, replace: bool = False) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            channel = await _messageable_channel(interaction, self.bot.config)
            message = await self.bot.publish_or_update(channel, replace=replace)
        except Exception as exc:
            LOGGER.exception("Publish command failed")
            await interaction.followup.send(f"Publish failed: {exc}", ephemeral=True)
            return
        await interaction.followup.send(f"Workboard ready: {message.jump_url}", ephemeral=True)

    @workboard.command(name="refresh", description="Refresh the saved workboard message")
    async def refresh(self, interaction: discord.Interaction) -> None:
        await interaction.response.defer(ephemeral=True, thinking=True)
        try:
            message = await self.bot.refresh_existing()
        except Exception as exc:
            LOGGER.exception("Refresh command failed")
            await interaction.followup.send(f"Refresh failed: {exc}", ephemeral=True)
            return
        await interaction.followup.send(f"Workboard refreshed: {message.jump_url}", ephemeral=True)

    @workboard.command(name="status", description="Show bot configuration status")
    async def status(self, interaction: discord.Interaction) -> None:
        repo_list = ", ".join(repo.full_name for repo in self.bot.config.repos)
        saved = self.bot.state.load_dashboard()
        saved_text = "not published" if saved is None else f"message {saved.message_id} in channel {saved.channel_id}"
        await interaction.response.send_message(
            (
                f"Tracking: {repo_list}\n"
                f"Refresh: every {self.bot.config.refresh_minutes} minutes\n"
                f"Saved dashboard: {saved_text}"
            ),
            ephemeral=True,
        )


async def _messageable_channel(interaction: discord.Interaction, config: BotConfig) -> discord.abc.Messageable:
    if config.workboard_channel_id is not None:
        channel = interaction.client.get_channel(config.workboard_channel_id)
        if channel is None:
            channel = await interaction.client.fetch_channel(config.workboard_channel_id)
        if isinstance(channel, discord.abc.Messageable):
            return channel
    if isinstance(interaction.channel, discord.abc.Messageable):
        return interaction.channel
    raise RuntimeError("Could not find a Discord channel to publish the workboard.")


def _to_discord_embed(board: RenderedBoard) -> discord.Embed:
    embed = discord.Embed(
        title=board.title,
        description=board.description,
        color=0x2F81F7,
        timestamp=datetime.now(timezone.utc),
    )
    for field in board.fields:
        embed.add_field(name=field.name, value=field.value or "-", inline=field.inline)
    embed.set_footer(text=board.footer)
    return embed


async def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config = load_config()
    bot = WorkboardBot(config)
    await bot.start(config.discord_bot_token)


def run() -> None:
    asyncio.run(main())
