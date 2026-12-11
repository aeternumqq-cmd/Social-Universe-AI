import discord
from discord.ext import commands, tasks
from discord import app_commands

from datetime import datetime, timedelta, timezone

from config import TOKEN
import database


# ==================================
# НАСТРОЙКИ
# ==================================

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


# ==================================
# СИСТЕМА УРОВНЕЙ
# ==================================

async def get_member_level(member: discord.Member) -> int:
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
                f"Требуется: {required_level}. "
                f"Твой уровень: {member_level}."
            )

        return True

    return app_commands.check(predicate)


# ==================================
# ОБЩАЯ ПРОВЕРКА ПРАВ
# ==================================

async def check_moderation_permissions(
    interaction: discord.Interaction,
    member: discord.Member
):
    moderator = interaction.user
    guild = interaction.guild

    if not isinstance(moderator, discord.Member):
        return "Не удалось определить модератора."

    if not moderator.guild_permissions.ban_members:
        return "У тебя нет Discord-права Ban Members."

    bot_member = guild.me

    if bot_member is None or not bot_member.guild_permissions.ban_members:
        return "У бота нет Discord-права Ban Members."

    if member.id == moderator.id:
        return "Нельзя применить наказание к самому себе."

    if member.id == guild.owner_id:
        return "Нельзя наказать владельца сервера."

    if member.bot:
        return "Нельзя наказать бота."

    moderator_level = await get_member_level(moderator)
    target_level = await get_member_level(member)

    if target_level >= moderator_level:
        return (
            "Нельзя наказать участника "
            "с равным или более высоким уровнем доступа."
        )

    if member.top_role >= bot_member.top_role:
        return "Роль участника выше или равна роли бота."

    if member.id == bot_member.id:
        return "Бот не может наказать самого себя."

    return None


# ==================================
# АВТОМАТИЧЕСКОЕ СНЯТИЕ БАНОВ
# ==================================

@tasks.loop(minutes=1)
async def check_expired_bans():
    try:
        expired_bans = await database.get_expired_bans()

        for ban in expired_bans:
            guild = bot.get_guild(int(ban["guild_id"]))

            if guild is None:
                continue

            user_id = int(ban["user_id"])

            try:
                await guild.unban(
                    discord.Object(id=user_id),
                    reason="Срок временного бана истёк."
                )

            except discord.NotFound:
                print(
                    f"Пользователь {user_id} уже не забанен."
                )

            except discord.Forbidden:
                print(
                    f"Нет прав для разбана пользователя {user_id}."
                )
                continue

            await database.end_ban(
                guild.id,
                user_id
            )

            await database.add_modlog(
                guild_id=guild.id,
                moderator_id=bot.user.id,
                target_user_id=user_id,
                action="AUTO_UNBAN",
                reason="Срок временного бана истёк."
            )

            print(
                f"Временный бан пользователя {user_id} завершён."
            )

    except Exception as error:
        print(f"Ошибка проверки банов: {error}")


# ==================================
# ЗАПУСК БОТА
# ==================================

@bot.event
async def on_ready():

    if not check_expired_bans.is_running():
        check_expired_bans.start()

    print("--------------------------------")
    print("Social Universe Bot запущен!")
    print(f"Имя: {bot.user}")
    print(f"ID: {bot.user.id}")
    print(f"Серверов: {len(bot.guilds)}")
    print("Автоматическая проверка банов активна.")
    print("--------------------------------")


# ==================================
# КОМАНДА WARN
# ==================================

@bot.tree.command(
    name="warn",
    description="Выдать предупреждение участнику"
)
@app_commands.guild_only()
@app_commands.describe(
    member="Участник",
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

        await database.add_warning(
            guild_id=interaction.guild.id,
            user_id=member.id,
            moderator_id=moderator.id,
            reason=reason
        )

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

        await interaction.followup.send(embed=embed)

    except Exception as error:
        print(f"Ошибка warn: {error}")

        await interaction.followup.send(
            "Не удалось выполнить команду.",
            ephemeral=True
        )


@warn.error
async def warn_error(interaction, error):
    message = (
        str(error)
        if isinstance(error, app_commands.CheckFailure)
        else "Произошла ошибка при выполнении команды."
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


# ==================================
# КОМАНДА BAN
# ==================================

@bot.tree.command(
    name="ban",
    description="Заблокировать участника сервера"
)
@app_commands.guild_only()
@app_commands.describe(
    member="Участник для блокировки",
    duration_minutes="Длительность в минутах. 0 — навсегда",
    reason="Причина блокировки"
)
@has_access("ban", default_level=3)
async def ban(
    interaction: discord.Interaction,
    member: discord.Member,
    duration_minutes: app_commands.Range[int, 0, 525600],
    reason: str
):
    await interaction.response.defer(ephemeral=True)

    try:
        error_message = await check_moderation_permissions(
            interaction,
            member
        )

        if error_message:
            await interaction.followup.send(
                error_message,
                ephemeral=True
            )
            return

        expires_at = None

        if duration_minutes > 0:
            expires_at = (
                datetime.now(timezone.utc)
                + timedelta(minutes=duration_minutes)
            ).isoformat()

        await interaction.guild.ban(
            member,
            reason=reason,
            delete_message_seconds=0
        )

        try:
            await database.add_ban(
                guild_id=interaction.guild.id,
                user_id=member.id,
                moderator_id=interaction.user.id,
                reason=reason,
                expires_at=expires_at
            )

            await database.add_modlog(
                guild_id=interaction.guild.id,
                moderator_id=interaction.user.id,
                target_user_id=member.id,
                action=(
                    "TEMP_BAN"
                    if duration_minutes > 0
                    else "PERMANENT_BAN"
                ),
                reason=reason
            )

        except Exception as database_error:
            print(
                f"Ошибка сохранения бана в Supabase: {database_error}"
            )

            await interaction.followup.send(
                "Участник заблокирован в Discord, "
                "но не удалось сохранить запись в Supabase. "
                "Проверь базу данных и срок бана вручную.",
                ephemeral=True
            )
            return

        embed = discord.Embed(
            title="🔨 Блокировка участника",
            color=discord.Color.red()
        )

        embed.add_field(
            name="Участник",
            value=f"{member} (`{member.id}`)",
            inline=False
        )

        embed.add_field(
            name="Модератор",
            value=interaction.user.mention,
            inline=True
        )

        embed.add_field(
            name="Срок",
            value=(
                f"{duration_minutes} минут"
                if duration_minutes > 0
                else "Перманентно"
            ),
            inline=True
        )

        embed.add_field(
            name="Причина",
            value=reason,
            inline=False
        )

        await interaction.followup.send(
            embed=embed,
            ephemeral=True
        )

    except discord.Forbidden:
        await interaction.followup.send(
            "Discord отказал в блокировке. "
            "Проверь права и иерархию ролей бота.",
            ephemeral=True
        )

    except discord.HTTPException as error:
        print(f"Ошибка Discord API: {error}")

        await interaction.followup.send(
            "Не удалось заблокировать участника.",
            ephemeral=True
        )

    except Exception as error:
        print(f"Ошибка ban: {error}")

        await interaction.followup.send(
            "Произошла неизвестная ошибка.",
            ephemeral=True
        )


# ==================================
# КОМАНДА UNBAN
# ==================================

@bot.tree.command(
    name="unban",
    description="Снять блокировку с пользователя"
)
@app_commands.guild_only()
@app_commands.describe(
    user_id="Discord ID пользователя",
    reason="Причина разблокировки"
)
@has_access("unban", default_level=3)
async def unban(
    interaction: discord.Interaction,
    user_id: str,
    reason: str
):
    await interaction.response.defer(ephemeral=True)

    try:
        if not user_id.isdigit():
            await interaction.followup.send(
                "Укажи корректный Discord ID.",
                ephemeral=True
            )
            return

        if not interaction.user.guild_permissions.ban_members:
            await interaction.followup.send(
                "У тебя нет Discord-права Ban Members.",
                ephemeral=True
            )
            return

        if not interaction.guild.me.guild_permissions.ban_members:
            await interaction.followup.send(
                "У бота нет Discord-права Ban Members.",
                ephemeral=True
            )
            return

        target_id = int(user_id)

        await interaction.guild.unban(
            discord.Object(id=target_id),
            reason=reason
        )

        await database.end_ban(
            interaction.guild.id,
            target_id
        )

        await database.add_modlog(
            guild_id=interaction.guild.id,
            moderator_id=interaction.user.id,
            target_user_id=target_id,
            action="MANUAL_UNBAN",
            reason=reason
        )

        await interaction.followup.send(
            f"Пользователь с ID `{target_id}` разблокирован.",
            ephemeral=True
        )

    except discord.NotFound:
        await interaction.followup.send(
            "Пользователь не найден в списке заблокированных.",
            ephemeral=True
        )

    except discord.Forbidden:
        await interaction.followup.send(
            "У бота недостаточно прав для разблокировки.",
            ephemeral=True
        )

    except Exception as error:
        print(f"Ошибка unban: {error}")

        await interaction.followup.send(
            "Не удалось выполнить разблокировку.",
            ephemeral=True
        )


@unban.error
async def unban_error(interaction, error):
    message = (
        str(error)
        if isinstance(error, app_commands.CheckFailure)
        else "Произошла ошибка при выполнении команды."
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


# ==================================
# ЗАПУСК
# ==================================

if not TOKEN:
    raise RuntimeError("Не найден DISCORD_TOKEN")

bot.run(TOKEN)