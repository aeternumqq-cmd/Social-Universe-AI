import discord
import traceback

from discord.ext import commands, tasks
from discord import app_commands

from datetime import datetime, timedelta, timezone

from config import TOKEN
import database


# ==========================================
# НАСТРОЙКИ И ИЕРАРХИЯ РОЛЕЙ
# ==========================================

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

intents = discord.Intents.default()
intents.members = True


# ==========================================
# BOT
# ==========================================

class SocialUniverseBot(commands.Bot):

    async def setup_hook(self):
        print("=" * 50)
        print("ЗАПУСК SOCIAL UNIVERSE BOT")
        print("=" * 50)

        print(f"Локальных команд: {len(self.tree.get_commands())}")

        print("[STARTUP] Проверка таблицы role_levels...")

        try:
            await database.check_role_levels_table()
        except Exception:
            print("[STARTUP] Ошибка проверки Supabase:")
            traceback.print_exc()

        try:
            synced = await self.tree.sync()

            print(f"Синхронизировано команд: {len(synced)}")

            for command in synced:
                print(f"/{command.name}")

        except Exception as error:
            print(
                f"Ошибка синхронизации: "
                f"{type(error).__name__}: {error}"
            )
            traceback.print_exc()
            raise


bot = SocialUniverseBot(
    command_prefix="!",
    intents=intents
)


# ==========================================
# ВСПОМОГАТЕЛЬНЫЕ ФУНКЦИИ
# ==========================================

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


def format_date(value):
    if value is None:
        return "Неизвестно"

    return discord.utils.format_dt(value, style="F")


def format_relative_date(value):
    if value is None:
        return "Неизвестно"

    return discord.utils.format_dt(value, style="R")


# ==========================================
# СИСТЕМА УРОВНЕЙ ДОСТУПА
# ==========================================

async def get_member_level(member: discord.Member):

    if member.id == member.guild.owner_id:
        return 10

    role_levels = await database.get_role_levels(
        member.guild.id
    )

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


# ==========================================
# ПРОВЕРКА ПРАВ МОДЕРАЦИИ
# ==========================================

async def check_moderation_permissions(
    interaction: discord.Interaction,
    member: discord.Member
):

    guild = interaction.guild
    moderator = interaction.user

    if guild is None:
        return "Команда доступна только на сервере."

    if not isinstance(moderator, discord.Member):
        return "Не удалось определить модератора."

    bot_member = guild.me

    if not moderator.guild_permissions.ban_members:
        return "У тебя нет права Ban Members."

    if bot_member is None:
        return "Не удалось определить бота."

    if not bot_member.guild_permissions.ban_members:
        return "У бота нет права Ban Members."

    if member.bot:
        return "Нельзя применить наказание к боту."

    if member.id == moderator.id:
        return "Нельзя наказать самого себя."

    if member.id == guild.owner_id:
        return "Нельзя наказать владельца сервера."

    if bot.user and member.id == bot.user.id:
        return "Бот не может наказать самого себя."

    moderator_level = await get_member_level(moderator)
    target_level = await get_member_level(member)

    if target_level >= moderator_level:
        return (
            "Нельзя наказать участника "
            "с равным или более высоким уровнем доступа."
        )

    if member.top_role >= bot_member.top_role:
        return "Роль участника выше или равна роли бота."

    return None


# ==========================================
# 👤 PROFILE — ПРОФИЛЬ УЧАСТНИКА
# ==========================================

@bot.tree.command(
    name="profile",
    description="Посмотреть профиль участника"
)
@app_commands.guild_only()
@app_commands.describe(
    member="Участник, чей профиль нужно посмотреть"
)
async def profile(
    interaction: discord.Interaction,
    member: discord.Member = None
):

    member = member or interaction.user

    embed = discord.Embed(
        title=f"👤 Профиль {member.display_name}",
        color=discord.Color.blurple()
    )

    embed.set_thumbnail(
        url=member.display_avatar.url
    )

    embed.add_field(
        name="Имя",
        value=member.display_name,
        inline=True
    )

    embed.add_field(
        name="Пользователь",
        value=str(member),
        inline=True
    )

    embed.add_field(
        name="ID",
        value=f"`{member.id}`",
        inline=False
    )

    embed.add_field(
        name="Дата регистрации",
        value=(
            f"{format_date(member.created_at)}\n"
            f"{format_relative_date(member.created_at)}"
        ),
        inline=False
    )

    embed.add_field(
        name="Дата вступления",
        value=(
            f"{format_date(member.joined_at)}\n"
            f"{format_relative_date(member.joined_at)}"
        ),
        inline=False
    )

    roles = [
        role.mention
        for role in reversed(member.roles)
        if not role.is_default()
    ]

    roles_text = ", ".join(roles) if roles else "Нет ролей"

    if len(roles_text) > 1000:
        roles_text = roles_text[:997] + "..."

    embed.add_field(
        name=f"Роли ({len(roles)})",
        value=roles_text,
        inline=False
    )

    embed.add_field(
        name="Бот",
        value="Да" if member.bot else "Нет",
        inline=True
    )

    embed.set_footer(
        text=f"Social Universe • {interaction.guild.name}"
    )

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True
    )


# ==========================================
# 👤 USERINFO — ПОДРОБНАЯ ИНФОРМАЦИЯ
# ==========================================

@bot.tree.command(
    name="userinfo",
    description="Получить подробную информацию об участнике"
)
@app_commands.guild_only()
@app_commands.describe(
    member="Участник для просмотра"
)
async def userinfo(
    interaction: discord.Interaction,
    member: discord.Member = None
):

    member = member or interaction.user

    embed = discord.Embed(
        title="📋 Информация об участнике",
        color=discord.Color.blue()
    )

    embed.set_thumbnail(
        url=member.display_avatar.url
    )

    embed.add_field(
        name="Имя на сервере",
        value=member.display_name,
        inline=True
    )

    embed.add_field(
        name="Имя пользователя",
        value=str(member),
        inline=True
    )

    embed.add_field(
        name="ID",
        value=f"`{member.id}`",
        inline=False
    )

    embed.add_field(
        name="Аккаунт создан",
        value=format_date(member.created_at),
        inline=False
    )

    embed.add_field(
        name="Вступил на сервер",
        value=format_date(member.joined_at),
        inline=False
    )

    embed.add_field(
        name="Самая высокая роль",
        value=member.top_role.mention,
        inline=True
    )

    embed.add_field(
        name="Количество ролей",
        value=str(len(member.roles) - 1),
        inline=True
    )

    embed.add_field(
        name="Уровень доступа Social Universe",
        value=str(await get_member_level(member)),
        inline=True
    )

    permissions = []

    if member.guild_permissions.administrator:
        permissions.append("Administrator")

    if member.guild_permissions.manage_guild:
        permissions.append("Manage Server")

    if member.guild_permissions.manage_roles:
        permissions.append("Manage Roles")

    if member.guild_permissions.manage_messages:
        permissions.append("Manage Messages")

    if member.guild_permissions.ban_members:
        permissions.append("Ban Members")

    if member.guild_permissions.kick_members:
        permissions.append("Kick Members")

    if member.guild_permissions.moderate_members:
        permissions.append("Moderate Members")

    embed.add_field(
        name="Основные разрешения",
        value=", ".join(permissions) if permissions else "Нет особых разрешений",
        inline=False
    )

    embed.add_field(
        name="Бот",
        value="Да" if member.bot else "Нет",
        inline=True
    )

    embed.add_field(
        name="Бустер сервера",
        value="Да" if member.premium_since else "Нет",
        inline=True
    )

    embed.set_footer(
        text=f"Social Universe • ID: {member.id}"
    )

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True
    )


# ==========================================
# 🌐 SERVERINFO — ИНФОРМАЦИЯ О СЕРВЕРЕ
# ==========================================

@bot.tree.command(
    name="serverinfo",
    description="Посмотреть информацию о сервере"
)
@app_commands.guild_only()
async def serverinfo(
    interaction: discord.Interaction
):

    guild = interaction.guild

    embed = discord.Embed(
        title=f"🌐 {guild.name}",
        color=discord.Color.blurple()
    )

    if guild.icon:
        embed.set_thumbnail(
            url=guild.icon.url
        )

    embed.add_field(
        name="Название",
        value=guild.name,
        inline=True
    )

    embed.add_field(
        name="ID сервера",
        value=f"`{guild.id}`",
        inline=True
    )

    embed.add_field(
        name="Владелец",
        value=f"<@{guild.owner_id}>",
        inline=False
    )

    embed.add_field(
        name="Участники",
        value=str(guild.member_count or "Неизвестно"),
        inline=True
    )

    embed.add_field(
        name="Создан",
        value=format_date(guild.created_at),
        inline=False
    )

    embed.add_field(
        name="Уровень бустов",
        value=str(guild.premium_tier),
        inline=True
    )

    embed.add_field(
        name="Количество бустов",
        value=str(guild.premium_subscription_count or 0),
        inline=True
    )

    embed.add_field(
        name="Количество ролей",
        value=str(len(guild.roles)),
        inline=True
    )

    embed.add_field(
        name="Количество каналов",
        value=str(len(guild.channels)),
        inline=True
    )

    embed.add_field(
        name="Уровень проверки",
        value=str(guild.verification_level),
        inline=True
    )

    embed.add_field(
        name="Регион",
        value="Определяется Discord",
        inline=True
    )

    if guild.description:
        embed.add_field(
            name="Описание",
            value=guild.description[:1000],
            inline=False
        )

    if guild.banner:
        embed.set_image(
            url=guild.banner.url
        )

    embed.set_footer(
        text=f"Social Universe • {guild.name}"
    )

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True
    )


# ==========================================
# 🖼️ AVATAR — ПРОСМОТР АВАТАРА
# ==========================================

@bot.tree.command(
    name="avatar",
    description="Посмотреть аватар участника"
)
@app_commands.guild_only()
@app_commands.describe(
    member="Участник, чей аватар нужно посмотреть"
)
async def avatar(
    interaction: discord.Interaction,
    member: discord.Member = None
):

    member = member or interaction.user

    embed = discord.Embed(
        title=f"🖼️ Аватар {member.display_name}",
        color=discord.Color.blurple()
    )

    embed.set_image(
        url=member.display_avatar.with_size(1024).url
    )

    embed.add_field(
        name="Ссылка",
        value=f"[Открыть оригинал]({member.display_avatar.url})",
        inline=False
    )

    embed.set_footer(
        text=f"ID: {member.id}"
    )

    await interaction.response.send_message(
        embed=embed,
        ephemeral=True
    )


# ==========================================
# АВТОМАТИЧЕСКАЯ ВЫДАЧА MEMBER
# ==========================================

@bot.event
async def on_member_join(member: discord.Member):

    print(
        f"[JOIN EVENT] Новый участник: "
        f"{member} | ID: {member.id} | "
        f"Сервер: {member.guild.name}"
    )

    if member.bot:
        print("[JOIN INFO] Вступил бот. Выдача Member пропущена.")
        return

    try:
        role = discord.utils.get(
            member.guild.roles,
            name=MEMBER_ROLE_NAME
        )

        if role is None:
            print(
                f"[JOIN ERROR] Роль "
                f"{MEMBER_ROLE_NAME} не найдена."
            )
            return

        bot_member = member.guild.me

        if bot_member is None:
            print("[JOIN ERROR] Не удалось определить бота.")
            return

        if not bot_member.guild_permissions.manage_roles:
            print(
                "[JOIN ERROR] У бота отсутствует "
                "разрешение Manage Roles."
            )
            return

        if role >= bot_member.top_role:
            print(
                "[JOIN ERROR] Роль Member находится выше "
                "или на одном уровне с ролью бота. "
                "Подними роль бота выше Member."
            )
            return

        if role in member.roles:
            print(
                f"[JOIN INFO] Участник {member} "
                "уже имеет роль Member."
            )
            return

        await member.add_roles(
            role,
            reason="Автоматическая выдача роли новому участнику"
        )

        print(
            f"[JOIN SUCCESS] Роль Member выдана: "
            f"{member} ({member.id})"
        )

    except discord.Forbidden:
        print(
            "[JOIN ERROR] Discord запретил выдачу роли. "
            "Проверь разрешения и иерархию ролей."
        )

    except discord.HTTPException as error:
        print(
            f"[JOIN HTTP ERROR] "
            f"{type(error).__name__}: {error}"
        )

    except Exception:
        print("[JOIN CRITICAL ERROR]")
        traceback.print_exc()


# ==========================================
# АВТОМАТИЧЕСКОЕ СНЯТИЕ ВРЕМЕННЫХ БАНОВ
# ==========================================

@tasks.loop(minutes=1)
async def check_expired_bans():

    try:
        expired_bans = await database.get_expired_bans()

        for ban_record in expired_bans:

            try:
                guild = bot.get_guild(
                    int(ban_record["guild_id"])
                )

                if guild is None:
                    continue

                user_id = int(ban_record["user_id"])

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
                        f"Нет прав для разбана {user_id}."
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
                    f"Временный бан {user_id} завершён."
                )

            except Exception:
                print("[AUTO UNBAN ERROR]")
                traceback.print_exc()

    except Exception:
        print("[EXPIRED BANS CHECK ERROR]")
        traceback.print_exc()


@check_expired_bans.before_loop
async def before_check_expired_bans():
    await bot.wait_until_ready()


# ==========================================
# ЗАПУСК БОТА
# ==========================================

@bot.event
async def on_ready():

    if not check_expired_bans.is_running():
        check_expired_bans.start()

    print("=" * 50)
    print("SOCIAL UNIVERSE BOT ЗАПУЩЕН")
    print(f"Имя: {bot.user}")
    print(f"ID: {bot.user.id}")
    print(f"Серверов: {len(bot.guilds)}")
    print("Автовыдача Member активна.")
    print("Автоматическая проверка банов активна.")
    print("=" * 50)


# ==========================================
# WARN — ПРЕДУПРЕЖДЕНИЕ
# ==========================================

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

    try:
        if member.bot:
            await safe_reply(
                interaction,
                "Нельзя выдать предупреждение боту."
            )
            return

        if member.id == moderator.id:
            await safe_reply(
                interaction,
                "Нельзя предупредить самого себя."
            )
            return

        if member.id == interaction.guild.owner_id:
            await safe_reply(
                interaction,
                "Нельзя предупредить владельца сервера."
            )
            return

        moderator_level = await get_member_level(moderator)
        target_level = await get_member_level(member)

        if target_level >= moderator_level:
            await safe_reply(
                interaction,
                "Недостаточно прав для наказания этого участника."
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

        await interaction.followup.send(embed=embed)

    except Exception:
        print("[WARN ERROR]")
        traceback.print_exc()

        await safe_reply(
            interaction,
            "Не удалось выполнить команду."
        )


# ==========================================
# BAN — ВРЕМЕННАЯ И ПОСТОЯННАЯ БЛОКИРОВКА
# ==========================================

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

        except Exception:
            print("[BAN SUPABASE ERROR]")
            traceback.print_exc()

            await interaction.followup.send(
                "Бан применён в Discord, но не сохранён "
                "в базе данных. Проверь Supabase.",
                ephemeral=True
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

        await interaction.followup.send(embed=embed)

    except discord.Forbidden:
        await interaction.followup.send(
            "Discord отказал в блокировке. Проверь права бота.",
            ephemeral=True
        )

    except discord.HTTPException as error:
        print(f"Ошибка Discord API: {error}")
        traceback.print_exc()

        await interaction.followup.send(
            "Не удалось заблокировать участника.",
            ephemeral=True
        )

    except Exception:
        print("[BAN ERROR]")
        traceback.print_exc()

        await interaction.followup.send(
            "Произошла неизвестная ошибка.",
            ephemeral=True
        )


# ==========================================
# UNBAN — РУЧНАЯ РАЗБЛОКИРОВКА
# ==========================================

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
                "У тебя нет права Ban Members.",
                ephemeral=True
            )
            return

        guild = interaction.guild
        bot_member = guild.me

        if bot_member is None:
            await interaction.followup.send(
                "Не удалось определить бота.",
                ephemeral=True
            )
            return

        if not bot_member.guild_permissions.ban_members:
            await interaction.followup.send(
                "У бота нет права Ban Members.",
                ephemeral=True
            )
            return

        target_id = int(user_id)

        await guild.unban(
            discord.Object(id=target_id),
            reason=reason
        )

        await database.end_ban(
            guild.id,
            target_id
        )

        await database.add_modlog(
            guild_id=guild.id,
            moderator_id=interaction.user.id,
            target_user_id=target_id,
            action="MANUAL_UNBAN",
            reason=reason
        )

        await interaction.followup.send(
            f"Пользователь `{target_id}` разблокирован.",
            ephemeral=True
        )

    except discord.NotFound:
        await interaction.followup.send(
            "Пользователь не найден среди заблокированных.",
            ephemeral=True
        )

    except discord.Forbidden:
        await interaction.followup.send(
            "У бота недостаточно прав.",
            ephemeral=True
        )

    except Exception:
        print("[UNBAN ERROR]")
        traceback.print_exc()

        await interaction.followup.send(
            "Не удалось выполнить разблокировку.",
            ephemeral=True
        )


# ==========================================
# SETLEVEL — НАЗНАЧЕНИЕ УРОВНЯ РОЛИ
# ==========================================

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

    await interaction.response.defer(ephemeral=True)

    try:
        print("\n" + "=" * 60)
        print("[SETLEVEL] Команда получена")
        print(f"Сервер ID: {interaction.guild.id}")
        print(f"Роль: {role.name}")
        print(f"Роль ID: {role.id}")
        print(f"Уровень: {level}")
        print("=" * 60)

        result = await database.set_role_level(
            interaction.guild.id,
            role.id,
            level
        )

        print("[SETLEVEL SUCCESS] Уровень сохранён в Supabase.")
        print(f"[SETLEVEL RESULT] {result}")

        await interaction.followup.send(
            f"✅ Роли {role.mention} назначен уровень **{level}**.\n"
            "Изменение сохранено в Supabase.",
            ephemeral=True
        )

    except Exception as error:
        print("\n" + "=" * 60)
        print("[SETLEVEL DATABASE ERROR]")
        print(f"Тип: {type(error).__name__}")
        print(f"Сообщение: {str(error)}")

        for attribute in ("message", "code", "details", "hint"):
            print(
                f"{attribute}: "
                f"{getattr(error, attribute, None)}"
            )

        print("[SETLEVEL TRACEBACK]")
        traceback.print_exc()
        print("=" * 60 + "\n")

        await interaction.followup.send(
            "❌ Не удалось сохранить уровень роли.\n"
            "Подробная ошибка записана в GitHub Actions.",
            ephemeral=True
        )


# ==========================================
# REMOVELEVEL — УДАЛЕНИЕ УРОВНЯ РОЛИ
# ==========================================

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

        await interaction.response.send_message(
            f"Уровень роли {role.mention} удалён. "
            "Будет использоваться уровень по названию роли.",
            ephemeral=True
        )

    except Exception:
        print("[REMOVELEVEL ERROR]")
        traceback.print_exc()

        await safe_reply(
            interaction,
            "Не удалось удалить уровень."
        )


# ==========================================
# SETCOMMANDLEVEL — УРОВЕНЬ КОМАНДЫ
# ==========================================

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
        "unban"
    }

    if command_name not in allowed_commands:
        await safe_reply(
            interaction,
            "Можно настроить только warn, ban и unban."
        )
        return

    try:
        await database.set_command_level(
            interaction.guild.id,
            command_name,
            level
        )

        await interaction.response.send_message(
            f"Для `/{command_name}` установлен уровень {level}.",
            ephemeral=True
        )

    except Exception:
        print("[SETCOMMANDLEVEL ERROR]")
        traceback.print_exc()

        await safe_reply(
            interaction,
            "Не удалось изменить уровень команды."
        )


# ==========================================
# ОБРАБОТКА ОШИБОК SLASH-КОМАНД
# ==========================================

@bot.tree.error
async def on_app_command_error(
    interaction: discord.Interaction,
    error: app_commands.AppCommandError
):

    print(
        f"Ошибка Slash-команды: "
        f"{type(error).__name__}: {error}"
    )

    traceback.print_exception(
        type(error),
        error,
        error.__traceback__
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


# ==========================================
# ФИНАЛЬНЫЙ ЗАПУСК
# ==========================================

if not TOKEN:
    raise RuntimeError("Не найден DISCORD_TOKEN")

bot.run(TOKEN)