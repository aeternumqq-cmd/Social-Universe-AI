import discord
from discord.ext import commands, tasks
from discord import app_commands

from datetime import datetime, timedelta, timezone

from config import TOKEN
import database


# ============================================================
# НАСТРОЙКИ И ИЕРАРХИЯ РОЛЕЙ
# ============================================================

ROLE_LEVELS = {
    "Member": 1,
    "Low Moderator": 2,
    "Moderator": 3,
    "Low Administrator": 4,
    "Administrator": 5,
    "High Administrator": 6,
    "Curator": 7,
    "Manager": 8,
    "Co-Owner": 9,
    "Owner": 10,
}

MEMBER_ROLE_NAME = "Member"

MAX_TIMEOUT_MINUTES = 40320

intents = discord.Intents.default()
intents.members = True


# ============================================================
# ОСНОВА БОТА
# ============================================================

class SocialUniverseBot(commands.Bot):

    async def setup_hook(self):
        print("=" * 40)
        print("ЗАПУСК SOCIAL UNIVERSE BOT")
        print("=" * 40)

        try:
            await database.check_role_levels_table()
        except Exception as error:
            print(f"Ошибка проверки базы данных: {error}")

        print(f"Локальных команд: {len(self.tree.get_commands())}")

        try:
            synced = await self.tree.sync()
            print(f"Синхронизировано команд: {len(synced)}")

            for command in synced:
                print(f"/{command.name}")

        except Exception as error:
            print(f"Ошибка синхронизации: {error}")
            raise


bot = SocialUniverseBot(
    command_prefix="!",
    intents=intents
)


# ============================================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ============================================================

async def safe_reply(interaction, message, ephemeral=True):

    try:
        if interaction.response.is_done():
            await interaction.followup.send(
                message,
                ephemeral=ephemeral
            )
        else:
            await interaction.response.send_message(
                message,
                ephemeral=ephemeral
            )

    except discord.HTTPException as error:
        print(f"Ошибка отправки сообщения: {error}")


def is_server_owner(interaction):
    return (
        interaction.guild is not None
        and interaction.user.id == interaction.guild.owner_id
    )


def parse_records(records):
    """
    Преобразует список записей Supabase в словарь.
    Также поддерживает уже готовый словарь.
    """
    if isinstance(records, dict):
        return records

    result = {}

    if isinstance(records, list):
        for record in records:
            if not isinstance(record, dict):
                continue

            if "role_id" in record:
                result[str(record["role_id"])] = record.get(
                    "access_level", 1
                )

            elif "command_name" in record:
                result[record["command_name"]] = record.get(
                    "required_level", 1
                )

    return result


def parse_datetime(value):
    if not value:
        return None

    try:
        result = datetime.fromisoformat(
            value.replace("Z", "+00:00")
        )

        if result.tzinfo is None:
            result = result.replace(tzinfo=timezone.utc)

        return result

    except (ValueError, TypeError, AttributeError):
        return None


def format_duration(minutes):
    if minutes == 0:
        return "Навсегда"

    days, remainder = divmod(minutes, 1440)
    hours, mins = divmod(remainder, 60)

    parts = []

    if days:
        parts.append(f"{days} д.")

    if hours:
        parts.append(f"{hours} ч.")

    if mins:
        parts.append(f"{mins} мин.")

    return " ".join(parts)


# ============================================================
# СИСТЕМА УРОВНЕЙ ДОСТУПА
# ============================================================

async def get_member_level(member: discord.Member) -> int:

    if member.id == member.guild.owner_id:
        return 10

    role_levels = await database.get_role_levels(
        member.guild.id
    )

    role_levels = parse_records(role_levels)

    levels = []

    for role in member.roles:

        saved_level = role_levels.get(str(role.id))

        if saved_level is not None:
            levels.append(int(saved_level))
            continue

        default_level = ROLE_LEVELS.get(role.name)

        if default_level is not None:
            levels.append(default_level)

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

        required_levels = parse_records(required_levels)

        required_level = int(
            required_levels.get(command_name, default_level)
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


# ============================================================
# ПРОВЕРКА ИЕРАРХИИ И ПРАВ
# ============================================================

async def check_target_hierarchy(interaction, member):

    guild = interaction.guild
    moderator = interaction.user
    bot_member = guild.me

    if guild is None:
        return "Команда доступна только на сервере."

    if not isinstance(moderator, discord.Member):
        return "Не удалось определить модератора."

    if member.bot:
        return "Нельзя применить наказание к боту."

    if member.id == moderator.id:
        return "Нельзя наказать самого себя."

    if member.id == guild.owner_id:
        return "Нельзя наказать владельца сервера."

    if bot.user and member.id == bot.user.id:
        return "Бот не может наказать самого себя."

    if bot_member is None:
        return "Не удалось определить бота."

    moderator_level = await get_member_level(moderator)
    target_level = await get_member_level(member)

    if target_level >= moderator_level:
        return (
            "Нельзя наказать участника "
            "с равным или более высоким уровнем доступа."
        )

    if moderator.id != guild.owner_id:
        if moderator.top_role <= member.top_role:
            return (
                "Твоя высшая роль должна быть выше "
                "роли участника."
            )

    if bot_member.top_role <= member.top_role:
        return (
            "Роль участника выше или равна "
            "роли бота."
        )

    return None


async def check_moderation_permissions(
    interaction,
    member,
    permission="ban_members"
):

    hierarchy_error = await check_target_hierarchy(
        interaction,
        member
    )

    if hierarchy_error:
        return hierarchy_error

    moderator = interaction.user
    bot_member = interaction.guild.me

    if not getattr(moderator.guild_permissions, permission):
        return f"У тебя нет необходимого права: {permission}."

    if not getattr(bot_member.guild_permissions, permission):
        return f"У бота нет необходимого права: {permission}."

    return None


# ============================================================
# АВТОМАТИЧЕСКАЯ ВЫДАЧА MEMBER
# ============================================================

@bot.event
async def on_member_join(member: discord.Member):

    if member.bot:
        return

    role = discord.utils.get(
        member.guild.roles,
        name=MEMBER_ROLE_NAME
    )

    if role is None:
        print(f"Роль {MEMBER_ROLE_NAME} не найдена.")
        return

    bot_member = member.guild.me

    if bot_member is None:
        return

    if not bot_member.guild_permissions.manage_roles:
        print("У бота нет права Manage Roles.")
        return

    if role >= bot_member.top_role:
        print("Роль Member находится выше роли бота.")
        return

    try:
        await member.add_roles(
            role,
            reason="Автоматическая выдача роли новому участнику"
        )

        print(f"Роль Member выдана: {member}.")

    except discord.Forbidden:
        print("Discord запретил выдачу роли.")

    except discord.HTTPException as error:
        print(f"Ошибка выдачи Member: {error}")


# ============================================================
# АВТОМАТИЧЕСКОЕ СНЯТИЕ ВРЕМЕННЫХ БАНОВ
# ============================================================

@tasks.loop(minutes=1)
async def check_expired_bans():

    try:
        expired_bans = await database.get_expired_bans()

        for record in expired_bans:

            try:
                guild = bot.get_guild(int(record["guild_id"]))

                if guild is None:
                    continue

                user_id = int(record["user_id"])

                try:
                    await guild.unban(
                        discord.Object(id=user_id),
                        reason="Срок временного бана истёк."
                    )

                except discord.NotFound:
                    pass

                except discord.Forbidden:
                    print(f"Нет прав для разбана {user_id}.")
                    continue

                await database.end_ban(
                    guild.id,
                    user_id,
                    record.get("id")
                )

                await database.add_modlog(
                    guild_id=guild.id,
                    moderator_id=bot.user.id,
                    target_user_id=user_id,
                    action="AUTO_UNBAN",
                    reason="Срок временного бана истёк."
                )

                print(f"Временный бан {user_id} завершён.")

            except Exception as error:
                print(f"Ошибка обработки бана: {error}")

    except Exception as error:
        print(f"Ошибка проверки банов: {error}")


@check_expired_bans.before_loop
async def before_check_expired_bans():
    await bot.wait_until_ready()


# ============================================================
# АВТОМАТИЧЕСКОЕ СНЯТИЕ МУТОВ
# ============================================================

@tasks.loop(minutes=1)
async def check_expired_mutes():

    try:
        expired_mutes = await database.get_expired_mutes()

        for record in expired_mutes:

            try:
                guild = bot.get_guild(
                    int(record["guild_id"])
                )

                if guild is None:
                    continue

                user_id = int(record["user_id"])
                mute_id = record.get("id")
                mute_mode = record.get("mute_mode", "timeout")

                member = guild.get_member(user_id)

                if mute_mode == "role":

                    role_id = await database.get_mute_role(
                        guild.id
                    )

                    if member is not None and role_id is not None:

                        role = guild.get_role(role_id)

                        if role is not None and role in member.roles:

                            bot_member = guild.me

                            if (
                                bot_member is None
                                or not bot_member.guild_permissions.manage_roles
                                or role >= bot_member.top_role
                            ):
                                print(
                                    f"Не удалось снять роль мута "
                                    f"у {user_id}: проверь права бота."
                                )
                                continue

                            await member.remove_roles(
                                role,
                                reason="Срок мута истёк."
                            )

                elif mute_mode == "timeout":
                    # Discord самостоятельно снимает Timeout
                    # по окончании установленного срока.
                    pass

                await database.end_mute(
                    guild.id,
                    user_id,
                    mute_id
                )

                await database.add_modlog(
                    guild_id=guild.id,
                    moderator_id=bot.user.id,
                    target_user_id=user_id,
                    action="AUTO_UNMUTE",
                    reason="Срок мута истёк."
                )

                print(f"Мут {user_id} автоматически завершён.")

            except Exception as error:
                print(f"Ошибка снятия мута: {error}")

    except Exception as error:
        print(f"Ошибка проверки мутов: {error}")


@check_expired_mutes.before_loop
async def before_check_expired_mutes():
    await bot.wait_until_ready()


# ============================================================
# ЗАПУСК И СОСТОЯНИЕ БОТА
# ============================================================

@bot.event
async def on_ready():

    if not check_expired_bans.is_running():
        check_expired_bans.start()

    if not check_expired_mutes.is_running():
        check_expired_mutes.start()

    print("=" * 40)
    print("SOCIAL UNIVERSE BOT ЗАПУЩЕН")
    print(f"Имя: {bot.user}")
    print(f"ID: {bot.user.id}")
    print(f"Серверов: {len(bot.guilds)}")
    print("Автовыдача Member активна.")
    print("Автоматическая проверка банов активна.")
    print("Автоматическая проверка мутов активна.")
    print("=" * 40)


# ============================================================
# WARN — ПРЕДУПРЕЖДЕНИЕ
# ============================================================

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

    await interaction.response.defer(ephemeral=True)

    try:
        hierarchy_error = await check_target_hierarchy(
            interaction,
            member
        )

        if hierarchy_error:
            await safe_reply(interaction, hierarchy_error)
            return

        await database.add_warning(
            guild_id=interaction.guild.id,
            user_id=member.id,
            moderator_id=interaction.user.id,
            reason=reason
        )

        await database.add_modlog(
            guild_id=interaction.guild.id,
            moderator_id=interaction.user.id,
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
            value=interaction.user.mention,
            inline=True
        )

        embed.add_field(
            name="Причина",
            value=reason[:1024],
            inline=False
        )

        await interaction.followup.send(embed=embed)

    except Exception as error:
        print(f"Ошибка warn: {error}")
        await safe_reply(
            interaction,
            "Не удалось выполнить команду."
        )


# ============================================================
# BAN — ВРЕМЕННАЯ И ПОСТОЯННАЯ БЛОКИРОВКА
# ============================================================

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
            member,
            "ban_members"
        )

        if error_message:
            await safe_reply(interaction, error_message)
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
            print(f"Ошибка Supabase: {database_error}")

            try:
                await interaction.guild.unban(
                    discord.Object(id=member.id),
                    reason="Откат: не удалось сохранить бан в базе."
                )
            except Exception as rollback_error:
                print(f"Ошибка отката бана: {rollback_error}")

            await safe_reply(
                interaction,
                "Не удалось сохранить бан в базе данных. "
                "Проверь Supabase."
            )
            return

        embed = discord.Embed(
            title="🔨 Блокировка участника",
            color=discord.Color.red()
        )

        embed.add_field(
            name="Участник",
            value=f"{member} ({member.id})",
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
                format_duration(duration_minutes)
                if duration_minutes > 0
                else "Перманентно"
            ),
            inline=True
        )

        embed.add_field(
            name="Причина",
            value=reason[:1024],
            inline=False
        )

        await interaction.followup.send(embed=embed)

    except discord.Forbidden:
        await safe_reply(
            interaction,
            "Discord отказал в блокировке. Проверь права бота."
        )

    except Exception as error:
        print(f"Ошибка ban: {error}")
        await safe_reply(
            interaction,
            "Не удалось заблокировать участника."
        )


# ============================================================
# UNBAN — РУЧНАЯ РАЗБЛОКИРОВКА
# ============================================================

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
            await safe_reply(
                interaction,
                "Укажи корректный Discord ID."
            )
            return

        if not interaction.user.guild_permissions.ban_members:
            await safe_reply(
                interaction,
                "У тебя нет права Ban Members."
            )
            return

        if not interaction.guild.me.guild_permissions.ban_members:
            await safe_reply(
                interaction,
                "У бота нет права Ban Members."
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

        await safe_reply(
            interaction,
            f"Пользователь `{target_id}` разблокирован."
        )

    except discord.NotFound:
        await safe_reply(
            interaction,
            "Пользователь не найден среди заблокированных."
        )

    except discord.Forbidden:
        await safe_reply(
            interaction,
            "У бота недостаточно прав."
        )

    except Exception as error:
        print(f"Ошибка unban: {error}")
        await safe_reply(
            interaction,
            "Не удалось выполнить разблокировку."
        )


# ============================================================
# MUTE — ВЫДАЧА МУТА
# ============================================================

@bot.tree.command(
    name="mute",
    description="Выдать мут участнику"
)
@app_commands.guild_only()
@app_commands.describe(
    member="Участник",
    duration_minutes="Длительность в минутах. 0 — навсегда",
    reason="Причина мута"
)
@has_access("mute", default_level=2)
async def mute(
    interaction: discord.Interaction,
    member: discord.Member,
    duration_minutes: app_commands.Range[int, 0, 525600],
    reason: str
):

    await interaction.response.defer(ephemeral=True)

    try:
        mode = await database.get_mute_mode(
            interaction.guild.id
        )

        hierarchy_error = await check_target_hierarchy(
            interaction,
            member
        )

        if hierarchy_error:
            await safe_reply(interaction, hierarchy_error)
            return

        if await database.has_active_mute(
            interaction.guild.id,
            member.id
        ):
            await safe_reply(
                interaction,
                "У этого участника уже есть активный мут."
            )
            return

        bot_member = interaction.guild.me

        expires_at = None

        if duration_minutes > 0:
            expires_at = (
                datetime.now(timezone.utc)
                + timedelta(minutes=duration_minutes)
            ).isoformat()

        if mode == "timeout":

            if duration_minutes == 0:
                await safe_reply(
                    interaction,
                    "Discord Timeout не поддерживает "
                    "постоянный мут. Выбери режим Muted Role."
                )
                return

            if duration_minutes > MAX_TIMEOUT_MINUTES:
                await safe_reply(
                    interaction,
                    "Максимальная длительность Discord Timeout — "
                    "28 дней (40320 минут)."
                )
                return

            if not interaction.user.guild_permissions.moderate_members:
                await safe_reply(
                    interaction,
                    "У тебя нет права Moderate Members."
                )
                return

            if not bot_member.guild_permissions.moderate_members:
                await safe_reply(
                    interaction,
                    "У бота нет права Moderate Members."
                )
                return

            until = (
                datetime.now(timezone.utc)
                + timedelta(minutes=duration_minutes)
            )

            await member.timeout(
                until,
                reason=reason
            )

        elif mode == "role":

            if not bot_member.guild_permissions.manage_roles:
                await safe_reply(
                    interaction,
                    "У бота нет права Manage Roles."
                )
                return

            role_id = await database.get_mute_role(
                interaction.guild.id
            )

            if role_id is None:
                await safe_reply(
                    interaction,
                    "Роль мута ещё не настроена. "
                    "Используй /setmuterole."
                )
                return

            mute_role = interaction.guild.get_role(role_id)

            if mute_role is None:
                await safe_reply(
                    interaction,
                    "Настроенная роль мута не найдена. "
                    "Настрой её заново через /setmuterole."
                )
                return

            if mute_role.is_default() or mute_role.managed:
                await safe_reply(
                    interaction,
                    "Эту роль нельзя использовать для мута."
                )
                return

            if mute_role >= bot_member.top_role:
                await safe_reply(
                    interaction,
                    "Роль мута должна находиться ниже "
                    "высшей роли бота."
                )
                return

            if mute_role in member.roles:
                await safe_reply(
                    interaction,
                    "У участника уже есть роль мута."
                )
                return

            await member.add_roles(
                mute_role,
                reason=reason
            )

        else:
            await safe_reply(
                interaction,
                "Неизвестный режим мута."
            )
            return

        try:
            await database.add_mute(
                guild_id=interaction.guild.id,
                user_id=member.id,
                moderator_id=interaction.user.id,
                reason=reason,
                expires_at=expires_at,
                mute_mode=mode
            )

            await database.add_modlog(
                guild_id=interaction.guild.id,
                moderator_id=interaction.user.id,
                target_user_id=member.id,
                action="MUTE",
                reason=reason
            )

        except Exception as database_error:
            print(f"Ошибка сохранения мута: {database_error}")

            try:
                if mode == "timeout":
                    await member.timeout(
                        None,
                        reason="Откат: ошибка сохранения мута."
                    )

                elif mode == "role":
                    await member.remove_roles(
                        mute_role,
                        reason="Откат: ошибка сохранения мута."
                    )

            except Exception as rollback_error:
                print(f"Ошибка отката мута: {rollback_error}")

            await safe_reply(
                interaction,
                "Не удалось сохранить мут в базе. "
                "Проверь Supabase."
            )
            return

        embed = discord.Embed(
            title="🔇 Участник получил мут",
            color=discord.Color.orange()
        )

        embed.add_field(
            name="Участник",
            value=member.mention,
            inline=True
        )

        embed.add_field(
            name="Модератор",
            value=interaction.user.mention,
            inline=True
        )

        embed.add_field(
            name="Режим",
            value=(
                "Discord Timeout"
                if mode == "timeout"
                else "Muted Role"
            ),
            inline=True
        )

        embed.add_field(
            name="Длительность",
            value=format_duration(duration_minutes),
            inline=True
        )

        embed.add_field(
            name="Причина",
            value=reason[:1024],
            inline=False
        )

        await interaction.followup.send(embed=embed)

    except discord.Forbidden:
        await safe_reply(
            interaction,
            "Discord запретил выдать мут. "
            "Проверь права и иерархию ролей."
        )

    except Exception as error:
        print(f"Ошибка mute: {error}")
        await safe_reply(
            interaction,
            "Не удалось выдать мут."
        )


# ============================================================
# UNMUTE — СНЯТИЕ МУТА
# ============================================================

@bot.tree.command(
    name="unmute",
    description="Снять мут с участника"
)
@app_commands.guild_only()
@app_commands.describe(
    member="Участник",
    reason="Причина снятия мута"
)
@has_access("unmute", default_level=2)
async def unmute(
    interaction: discord.Interaction,
    member: discord.Member,
    reason: str
):

    await interaction.response.defer(ephemeral=True)

    try:
        hierarchy_error = await check_target_hierarchy(
            interaction,
            member
        )

        if hierarchy_error:
            await safe_reply(interaction, hierarchy_error)
            return

        records = await database.get_active_mutes(
            interaction.guild.id
        )

        user_records = [
            record for record in records
            if str(record.get("user_id")) == str(member.id)
        ]

        if not user_records:
            await safe_reply(
                interaction,
                "У участника нет активного мута в базе."
            )
            return

        bot_member = interaction.guild.me

        for record in user_records:

            mode = record.get("mute_mode", "timeout")

            if mode == "timeout":

                if not interaction.user.guild_permissions.moderate_members:
                    await safe_reply(
                        interaction,
                        "У тебя нет права Moderate Members."
                    )
                    return

                if not bot_member.guild_permissions.moderate_members:
                    await safe_reply(
                        interaction,
                        "У бота нет права Moderate Members."
                    )
                    return

                await member.timeout(
                    None,
                    reason=reason
                )

            elif mode == "role":

                if not bot_member.guild_permissions.manage_roles:
                    await safe_reply(
                        interaction,
                        "У бота нет права Manage Roles."
                    )
                    return

                role_id = await database.get_mute_role(
                    interaction.guild.id
                )

                if role_id is not None:
                    mute_role = interaction.guild.get_role(role_id)

                    if mute_role and mute_role in member.roles:

                        if mute_role >= bot_member.top_role:
                            await safe_reply(
                                interaction,
                                "Роль мута находится выше роли бота."
                            )
                            return

                        await member.remove_roles(
                            mute_role,
                            reason=reason
                        )

            await database.end_mute(
                interaction.guild.id,
                member.id,
                record.get("id")
            )

            await database.add_modlog(
                guild_id=interaction.guild.id,
                moderator_id=interaction.user.id,
                target_user_id=member.id,
                action="UNMUTE",
                reason=reason
            )

        await safe_reply(
            interaction,
            f"Мут с участника {member.mention} снят."
        )

    except discord.Forbidden:
        await safe_reply(
            interaction,
            "Discord запретил снять мут. Проверь права бота."
        )

    except Exception as error:
        print(f"Ошибка unmute: {error}")
        await safe_reply(
            interaction,
            "Не удалось снять мут."
        )


# ============================================================
# MUTES — СПИСОК АКТИВНЫХ МУТОВ
# ============================================================

@bot.tree.command(
    name="mutes",
    description="Показать активные муты сервера"
)
@app_commands.guild_only()
@has_access("mutes", default_level=2)
async def mutes(interaction: discord.Interaction):

    await interaction.response.defer(ephemeral=True)

    try:
        records = await database.get_active_mutes(
            interaction.guild.id
        )

        if not records:
            await safe_reply(
                interaction,
                "На сервере нет активных мутов."
            )
            return

        embed = discord.Embed(
            title="🔇 Активные муты Social Universe",
            color=discord.Color.orange()
        )

        for record in records[:15]:

            user_id = int(record["user_id"])
            mode = record.get("mute_mode", "timeout")

            expires = parse_datetime(
                record.get("expires_at")
            )

            if expires is None:
                duration = "Навсегда"
            else:
                duration = f"<t:{int(expires.timestamp())}:R>"

            mode_name = (
                "Discord Timeout"
                if mode == "timeout"
                else "Muted Role"
            )

            embed.add_field(
                name=f"Участник: {user_id}",
                value=(
                    f"Режим: {mode_name}\n"
                    f"Срок: {duration}\n"
                    f"Причина: {record.get('reason', 'Не указана')[:200]}"
                ),
                inline=False
            )

        if len(records) > 15:
            embed.set_footer(
                text=f"Показано 15 из {len(records)} записей."
            )

        await interaction.followup.send(
            embed=embed,
            ephemeral=True
        )

    except Exception as error:
        print(f"Ошибка mutes: {error}")
        await safe_reply(
            interaction,
            "Не удалось получить список мутов."
        )


# ============================================================
# SETMUTEMODE — ВЫБОР РЕЖИМА МУТА
# ============================================================

@bot.tree.command(
    name="setmutemode",
    description="Выбрать систему мутов сервера"
)
@app_commands.guild_only()
@app_commands.describe(
    mode="Выбери систему мута"
)
@app_commands.choices(
    mode=[
        app_commands.Choice(
            name="Discord Timeout",
            value="timeout"
        ),
        app_commands.Choice(
            name="Muted Role",
            value="role"
        )
    ]
)
async def setmutemode(
    interaction: discord.Interaction,
    mode: app_commands.Choice[str]
):

    if not is_server_owner(interaction):
        await safe_reply(
            interaction,
            "Только владелец сервера может менять режим мутов."
        )
        return

    try:
        if mode.value == "role":

            role_id = await database.get_mute_role(
                interaction.guild.id
            )

            if role_id is None:
                await safe_reply(
                    interaction,
                    "Сначала настрой роль через /setmuterole."
                )
                return

            role = interaction.guild.get_role(role_id)

            if role is None:
                await safe_reply(
                    interaction,
                    "Настроенная роль мута не найдена."
                )
                return

        await database.set_mute_mode(
            interaction.guild.id,
            mode.value
        )

        mode_name = (
            "Discord Timeout"
            if mode.value == "timeout"
            else "Muted Role"
        )

        await safe_reply(
            interaction,
            f"Режим мутов изменён на **{mode_name}**."
        )

    except Exception as error:
        print(f"Ошибка setmutemode: {error}")
        await safe_reply(
            interaction,
            "Не удалось изменить режим мутов."
        )


# ============================================================
# SETMUTEROLE — НАСТРОЙКА РОЛИ МУТА
# ============================================================

@bot.tree.command(
    name="setmuterole",
    description="Установить роль для системы Muted Role"
)
@app_commands.guild_only()
@app_commands.describe(
    role="Роль, которая будет выдаваться при муте"
)
async def setmuterole(
    interaction: discord.Interaction,
    role: discord.Role
):

    if not is_server_owner(interaction):
        await safe_reply(
            interaction,
            "Только владелец сервера может менять роль мута."
        )
        return

    try:
        bot_member = interaction.guild.me

        if role.is_default() or role.managed:
            await safe_reply(
                interaction,
                "Нельзя использовать эту роль."
            )
            return

        if bot_member is None:
            await safe_reply(
                interaction,
                "Не удалось определить бота."
            )
            return

        if not bot_member.guild_permissions.manage_roles:
            await safe_reply(
                interaction,
                "У бота нет права Manage Roles."
            )
            return

        if role >= bot_member.top_role:
            await safe_reply(
                interaction,
                "Роль мута должна находиться ниже роли бота."
            )
            return

        await database.set_mute_role(
            interaction.guild.id,
            role.id
        )

        await safe_reply(
            interaction,
            f"Роль мута установлена: {role.mention}."
        )

    except Exception as error:
        print(f"Ошибка setmuterole: {error}")
        await safe_reply(
            interaction,
            "Не удалось установить роль мута."
        )


# ============================================================
# REMOVEMUTEROLE — УДАЛЕНИЕ НАСТРОЙКИ РОЛИ
# ============================================================

@bot.tree.command(
    name="removemuterole",
    description="Удалить настроенную роль мута"
)
@app_commands.guild_only()
async def removemuterole(interaction: discord.Interaction):

    if not is_server_owner(interaction):
        await safe_reply(
            interaction,
            "Только владелец сервера может менять роль мута."
        )
        return

    try:
        await database.remove_mute_role(
            interaction.guild.id
        )

        await safe_reply(
            interaction,
            "Настройка роли мута удалена."
        )

    except Exception as error:
        print(f"Ошибка removemuterole: {error}")
        await safe_reply(
            interaction,
            "Не удалось удалить настройку роли мута."
        )


# ============================================================
# SETLEVEL — НАЗНАЧЕНИЕ УРОВНЯ РОЛИ
# ============================================================

@bot.tree.command(
    name="setlevel",
    description="Назначить роли уровень доступа"
)
@app_commands.guild_only()
@app_commands.describe(
    role="Роль",
    level="Уровень от 1 до 10"
)
async def setlevel(
    interaction: discord.Interaction,
    role: discord.Role,
    level: app_commands.Range[int, 1, 10]
):

    if not is_server_owner(interaction):
        await safe_reply(
            interaction,
            "Только владелец сервера может управлять уровнями."
        )
        return

    if role.is_default() or role.managed:
        await safe_reply(
            interaction,
            "Нельзя назначить уровень этой роли."
        )
        return

    expected_level = ROLE_LEVELS.get(role.name)

    if expected_level is not None and expected_level != level:
        await safe_reply(
            interaction,
            f"Для роли {role.name} предусмотрен уровень "
            f"{expected_level}, а не {level}."
        )
        return

    try:
        await database.set_role_level(
            interaction.guild.id,
            role.id,
            level
        )

        await safe_reply(
            interaction,
            f"Роли {role.mention} назначен уровень {level}."
        )

    except Exception as error:
        print(f"Ошибка setlevel: {error}")
        await safe_reply(
            interaction,
            "Не удалось сохранить уровень."
        )


# ============================================================
# REMOVELEVEL — УДАЛЕНИЕ УРОВНЯ РОЛИ
# ============================================================

@bot.tree.command(
    name="removelevel",
    description="Удалить уровень доступа роли"
)
@app_commands.guild_only()
@app_commands.describe(role="Роль")
async def removelevel(
    interaction: discord.Interaction,
    role: discord.Role
):

    if not is_server_owner(interaction):
        await safe_reply(
            interaction,
            "Только владелец сервера может управлять уровнями."
        )
        return

    try:
        await database.remove_role_level(
            interaction.guild.id,
            role.id
        )

        await safe_reply(
            interaction,
            f"Уровень роли {role.mention} удалён. "
            "Будет использоваться уровень по названию роли."
        )

    except Exception as error:
        print(f"Ошибка removelevel: {error}")
        await safe_reply(
            interaction,
            "Не удалось удалить уровень."
        )


# ============================================================
# SETCOMMANDLEVEL — УРОВЕНЬ ДОСТУПА КОМАНДЫ
# ============================================================

@bot.tree.command(
    name="setcommandlevel",
    description="Изменить необходимый уровень команды"
)
@app_commands.guild_only()
@app_commands.describe(
    command_name="Название команды без /",
    level="Уровень от 1 до 10"
)
async def setcommandlevel(
    interaction: discord.Interaction,
    command_name: str,
    level: app_commands.Range[int, 1, 10]
):

    if not is_server_owner(interaction):
        await safe_reply(
            interaction,
            "Только владелец сервера может менять настройки."
        )
        return

    command_name = command_name.lower().strip()

    allowed_commands = {
        "warn",
        "ban",
        "unban",
        "mute",
        "unmute",
        "mutes"
    }

    if command_name not in allowed_commands:
        await safe_reply(
            interaction,
            "Неизвестная команда для настройки уровня."
        )
        return

    try:
        await database.set_command_level(
            interaction.guild.id,
            command_name,
            level
        )

        await safe_reply(
            interaction,
            f"Для `/{command_name}` установлен уровень {level}."
        )

    except Exception as error:
        print(f"Ошибка setcommandlevel: {error}")
        await safe_reply(
            interaction,
            "Не удалось изменить уровень команды."
        )


# ============================================================
# ОБРАБОТКА ОШИБОК SLASH-КОМАНД
# ============================================================

@bot.tree.error
async def on_app_command_error(
    interaction: discord.Interaction,
    error: app_commands.AppCommandError
):

    print(
        f"Ошибка Slash-команды: "
        f"{type(error).__name__}: {error}"
    )

    if isinstance(error, app_commands.CheckFailure):

        message = str(error)

        if (
            not message
            or message == "The check functions for command failed."
        ):
            message = "У тебя недостаточно прав."

    else:
        message = "Произошла ошибка при выполнении команды."

    await safe_reply(interaction, message)


# ============================================================
# ФИНАЛЬНЫЙ ЗАПУСК
# ============================================================

if not TOKEN:
    raise RuntimeError("Не найден DISCORD_TOKEN")

bot.run(TOKEN)