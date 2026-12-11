import discord
from discord.ext import commands, tasks
from discord import app_commands

from config import TOKEN
import database


# =====================================
# BOT CONFIGURATION
# =====================================

intents = discord.Intents.default()
intents.members = True


class SocialUniverseBot(commands.Bot):
    async def setup_hook(self):
        try:
            synced = await self.tree.sync()
            print(f"Синхронизировано команд: {len(synced)}")
        except Exception as error:
            print(f"Ошибка синхронизации: {error}")


bot = SocialUniverseBot(
    command_prefix="!",
    intents=intents
)


# =====================================
# ACCESS LEVEL SYSTEM
# =====================================

async def get_member_level(member: discord.Member) -> int:
    """
    Уровень участника:
    1 — Member
    10 — Co-owner

    Владелец Discord-сервера всегда имеет уровень 10.
    """

    if member.id == member.guild.owner_id:
        return 10

    role_levels = await database.get_role_levels(
        member.guild.id
    )

    levels = [
        role_levels[str(role.id)]
        for role in member.roles
        if str(role.id) in role_levels
    ]

    return max(levels, default=1)


def has_access(command_name: str, default_level: int = 2):
    async def predicate(interaction: discord.Interaction):

        if interaction.guild is None:
            raise app_commands.CheckFailure(
                "Команда доступна только на сервере."
            )

        if not isinstance(interaction.user, discord.Member):
            raise app_commands.CheckFailure(
                "Не удалось определить участника."
            )

        required_levels = await database.get_command_levels(
            interaction.guild.id
        )

        required_level = required_levels.get(
            command_name,
            default_level
        )

        member_level = await get_member_level(
            interaction.user
        )

        if member_level < required_level:
            raise app_commands.CheckFailure(
                f"Недостаточный уровень доступа. "
                f"Требуется уровень: {required_level}. "
                f"Твой уровень: {member_level}."
            )

        return True

    return app_commands.check(predicate)


# =====================================
# BOT EVENTS
# =====================================

@bot.event
async def on_ready():
    print("--------------------------------")
    print("Social Universe Bot запущен!")
    print(f"Имя: {bot.user}")
    print(f"ID: {bot.user.id}")
    print(f"Серверов: {len(bot.guilds)}")
    print("--------------------------------")


# =====================================
# WARN COMMAND
# =====================================

@bot.tree.command(
    name="warn",
    description="Выдать предупреждение участнику"
)
@app_commands.guild_only()
@app_commands.describe(
    member="Участник, которому выдаётся предупреждение",
    reason="Причина предупреждения"
)
@has_access("warn", default_level=2)
async def warn(
    interaction: discord.Interaction,
    member: discord.Member,
    reason: str
):

    moderator = interaction.user

    if member.bot:
        await interaction.response.send_message(
            "Нельзя выдать предупреждение боту.",
            ephemeral=True
        )
        return

    if member.id == moderator.id:
        await interaction.response.send_message(
            "Нельзя выдать предупреждение самому себе.",
            ephemeral=True
        )
        return

    if member.id == interaction.guild.owner_id:
        await interaction.response.send_message(
            "Нельзя выдать предупреждение владельцу сервера.",
            ephemeral=True
        )
        return

    try:
        moderator_level = await get_member_level(moderator)
        target_level = await get_member_level(member)

        if target_level >= moderator_level:
            await interaction.response.send_message(
                "Нельзя выдать предупреждение участнику "
                "с равным или более высоким уровнем доступа.",
                ephemeral=True
            )
            return

        await interaction.response.defer(ephemeral=True)

        # Сохранение предупреждения в Supabase
        await database.add_warning(
            guild_id=interaction.guild.id,
            user_id=member.id,
            moderator_id=moderator.id,
            reason=reason
        )

        # Запись в журнал модерации
        await database.add_modlog(
            guild_id=interaction.guild.id,
            moderator_id=moderator.id,
            target_user_id=member.id,
            action="WARN",
            reason=reason
        )

        embed = discord.Embed(
            title="⚠️ Новое предупреждение",
            color=discord.Color.orange()
        )

        embed.add_field(
            name="Участник",
            value=member.mention,
            inline=True
        )

        embed.add_field(
            name="Модератор",
            value=moderator.mention,
            inline=True
        )

        embed.add_field(
            name="Причина",
            value=reason,
            inline=False
        )

        embed.set_footer(
            text="Social Universe Moderation"
        )

        await interaction.followup.send(
            embed=embed,
            ephemeral=True
        )

    except Exception as error:
        print(f"Ошибка команды warn: {error}")

        message = (
            "Не удалось выполнить команду. "
            "Проверь подключение к Supabase."
        )

        if interaction.response.is_done():
            await interaction.followup.send(
                message,
                ephemeral=True
            )
        else:
            await interaction.response.send_message(
                message,
                ephemeral=True
            )


# =====================================
# COMMAND ERROR HANDLING
# =====================================

@warn.error
async def warn_error(
    interaction: discord.Interaction,
    error: app_commands.AppCommandError
):

    if isinstance(error, app_commands.CheckFailure):
        message = str(error)

        if not message or message == "The check functions for command failed.":
            message = "У тебя недостаточно прав для этой команды."

    else:
        print(f"Ошибка Slash-команды: {error}")
        message = "Произошла ошибка при выполнении команды."

    if interaction.response.is_done():
        await interaction.followup.send(
            message,
            ephemeral=True
        )
    else:
        await interaction.response.send_message(
            message,
            ephemeral=True
        )


# =====================================
# START BOT
# =====================================

if not TOKEN:
    raise RuntimeError("Не найден DISCORD_TOKEN")

bot.run(TOKEN)