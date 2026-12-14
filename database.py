import asyncio
import traceback
from datetime import datetime, timezone

from supabase import create_client
from config import SUPABASE_URL, SUPABASE_KEY


# =====================================
# SUPABASE CONNECTION
# =====================================

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)


async def run_query(function):
    return await asyncio.to_thread(function)


def log_database_error(operation, error):
    print("\n" + "=" * 60)
    print(f"[SUPABASE ERROR] Операция: {operation}")
    print(f"Тип ошибки: {type(error).__name__}")
    print(f"Сообщение: {str(error)}")

    for attribute in ("message", "code", "details", "hint"):
        print(
            f"{attribute}: "
            f"{getattr(error, attribute, None)}"
        )

    response = getattr(error, "response", None)

    if response is not None:
        print(
            f"HTTP status: "
            f"{getattr(response, 'status_code', None)}"
        )

        try:
            print(f"HTTP response: {response.text}")
        except Exception:
            pass

    print("[SUPABASE TRACEBACK]")
    traceback.print_exc()
    print("=" * 60 + "\n")


# =====================================
# STARTUP CHECK
# =====================================

async def check_role_levels_table():

    def query():
        return supabase.table("role_levels").select(
            "role_id, access_level"
        ).limit(1).execute().data

    try:
        result = await run_query(query)

        print(
            "[SUPABASE CHECK SUCCESS] "
            f"role_levels доступна. Строк: {len(result)}"
        )

        return True

    except Exception as error:
        log_database_error("Проверка role_levels", error)
        return False


# =====================================
# WARNINGS
# =====================================

async def add_warning(guild_id, user_id, moderator_id, reason):

    def query():
        return supabase.table("warnings").insert({
            "guild_id": str(guild_id),
            "user_id": str(user_id),
            "moderator_id": str(moderator_id),
            "reason": reason,
            "active": True
        }).execute().data

    return await run_query(query)


async def get_warnings(guild_id, user_id):

    def query():
        return supabase.table("warnings").select("*").eq(
            "guild_id", str(guild_id)
        ).eq(
            "user_id", str(user_id)
        ).order(
            "created_at", desc=True
        ).execute().data

    return await run_query(query)


async def remove_warning(guild_id, warning_id):

    def query():
        return supabase.table("warnings").update({
            "active": False
        }).eq(
            "guild_id", str(guild_id)
        ).eq(
            "id", warning_id
        ).eq(
            "active", True
        ).execute().data

    return await run_query(query)


async def clear_warnings(guild_id, user_id):

    def query():
        return supabase.table("warnings").update({
            "active": False
        }).eq(
            "guild_id", str(guild_id)
        ).eq(
            "user_id", str(user_id)
        ).eq(
            "active", True
        ).execute().data

    return await run_query(query)


# =====================================
# MUTES
# =====================================

async def add_mute(
    guild_id,
    user_id,
    moderator_id,
    reason,
    expires_at=None
):
    payload = {
        "guild_id": str(guild_id),
        "user_id": str(user_id),
        "moderator_id": str(moderator_id),
        "reason": reason,
        "expires_at": expires_at,
        "active": True
    }

    def query():
        return supabase.table("mutes").insert(
            payload
        ).execute().data

    return await run_query(query)


async def get_active_mutes(guild_id):

    def query():
        return supabase.table("mutes").select("*").eq(
            "guild_id", str(guild_id)
        ).eq(
            "active", True
        ).execute().data

    return await run_query(query)


async def get_expired_mutes():

    def query():
        now = datetime.now(timezone.utc).isoformat()

        return supabase.table("mutes").select("*").eq(
            "active", True
        ).not_.is_(
            "expires_at", "null"
        ).lte(
            "expires_at", now
        ).execute().data

    return await run_query(query)


async def end_mute(guild_id, user_id, mute_id=None):

    def query():
        request = supabase.table("mutes").update({
            "active": False
        }).eq(
            "guild_id", str(guild_id)
        ).eq(
            "user_id", str(user_id)
        ).eq(
            "active", True
        )

        if mute_id is not None:
            request = request.eq("id", mute_id)

        return request.execute().data

    return await run_query(query)


async def has_active_mute(guild_id, user_id):

    def query():
        return supabase.table("mutes").select(
            "id"
        ).eq(
            "guild_id", str(guild_id)
        ).eq(
            "user_id", str(user_id)
        ).eq(
            "active", True
        ).limit(1).execute().data

    result = await run_query(query)

    return bool(result)


# =====================================
# BANS
# =====================================

async def add_ban(
    guild_id,
    user_id,
    moderator_id,
    reason,
    expires_at=None
):

    def query():
        return supabase.table("bans").insert({
            "guild_id": str(guild_id),
            "user_id": str(user_id),
            "moderator_id": str(moderator_id),
            "reason": reason,
            "expires_at": expires_at,
            "active": True
        }).execute().data

    return await run_query(query)


async def get_active_bans(guild_id):

    def query():
        return supabase.table("bans").select("*").eq(
            "guild_id", str(guild_id)
        ).eq(
            "active", True
        ).execute().data

    return await run_query(query)


async def get_expired_bans():

    def query():
        now = datetime.now(timezone.utc).isoformat()

        return supabase.table("bans").select("*").eq(
            "active", True
        ).not_.is_(
            "expires_at", "null"
        ).lte(
            "expires_at", now
        ).execute().data

    return await run_query(query)


async def end_ban(guild_id, user_id, ban_id=None):

    def query():
        request = supabase.table("bans").update({
            "active": False
        }).eq(
            "guild_id", str(guild_id)
        ).eq(
            "user_id", str(user_id)
        ).eq(
            "active", True
        )

        if ban_id is not None:
            request = request.eq("id", ban_id)

        return request.execute().data

    return await run_query(query)


# =====================================
# MODERATION LOGS
# =====================================

async def add_modlog(
    guild_id,
    moderator_id,
    target_user_id,
    action,
    reason=None
):

    def query():
        return supabase.table("moderation_logs").insert({
            "guild_id": str(guild_id),
            "moderator_id": str(moderator_id),
            "target_user_id": str(target_user_id),
            "action": action,
            "reason": reason
        }).execute().data

    return await run_query(query)


async def get_modlogs(guild_id, limit=20):

    def query():
        safe_limit = max(1, min(int(limit), 100))

        return supabase.table("moderation_logs").select("*").eq(
            "guild_id", str(guild_id)
        ).order(
            "created_at", desc=True
        ).limit(
            safe_limit
        ).execute().data

    return await run_query(query)


# =====================================
# ROLE LEVELS
# =====================================

async def get_role_levels(guild_id):

    def query():
        return supabase.table("role_levels").select(
            "role_id, access_level"
        ).eq(
            "guild_id", str(guild_id)
        ).execute().data

    rows = await run_query(query)

    return {
        str(row["role_id"]): int(row["access_level"])
        for row in rows
    }


async def set_role_level(guild_id, role_id, level):

    level = int(level)

    if not 1 <= level <= 10:
        raise ValueError("Уровень должен быть от 1 до 10.")

    payload = {
        "guild_id": str(guild_id),
        "role_id": str(role_id),
        "access_level": level
    }

    def query():
        return supabase.table("role_levels").upsert(
            payload,
            on_conflict="guild_id,role_id"
        ).execute().data

    try:
        result = await run_query(query)

        print(
            "[ROLE LEVEL SAVE SUCCESS] "
            f"guild_id={guild_id}, "
            f"role_id={role_id}, "
            f"access_level={level}"
        )

        return result

    except Exception as error:
        log_database_error("Сохранение уровня роли", error)
        raise


async def remove_role_level(guild_id, role_id):

    def query():
        return supabase.table("role_levels").delete().eq(
            "guild_id", str(guild_id)
        ).eq(
            "role_id", str(role_id)
        ).execute().data

    return await run_query(query)


# =====================================
# COMMAND LEVELS
# =====================================

async def get_command_levels(guild_id):

    def query():
        return supabase.table("command_levels").select(
            "command_name, required_level"
        ).eq(
            "guild_id", str(guild_id)
        ).execute().data

    rows = await run_query(query)

    return {
        row["command_name"]: int(row["required_level"])
        for row in rows
    }


async def set_command_level(guild_id, command_name, level):

    level = int(level)

    if not 1 <= level <= 10:
        raise ValueError("Уровень должен быть от 1 до 10.")

    def query():
        return supabase.table("command_levels").upsert({
            "guild_id": str(guild_id),
            "command_name": command_name,
            "required_level": level
        }, on_conflict="guild_id,command_name").execute().data

    return await run_query(query)


# =====================================
# GUILD SETTINGS
# =====================================

async def get_guild_settings(guild_id):

    def query():
        return supabase.table("guild_settings").select(
            "settings"
        ).eq(
            "guild_id", str(guild_id)
        ).execute().data

    rows = await run_query(query)

    if not rows:
        return {}

    return rows[0].get("settings") or {}


async def update_guild_settings(guild_id, settings):

    if not isinstance(settings, dict):
        raise TypeError("Настройки должны быть словарём.")

    current = await get_guild_settings(guild_id)
    current.update(settings)

    def query():
        return supabase.table("guild_settings").upsert({
            "guild_id": str(guild_id),
            "settings": current
        }, on_conflict="guild_id").execute().data

    await run_query(query)

    return current


# =====================================
# MUTE MODE SETTINGS
# =====================================

VALID_MUTE_MODES = {
    "timeout",
    "role"
}


async def get_mute_mode(guild_id):

    settings = await get_guild_settings(guild_id)

    mode = settings.get("mute_mode", "timeout")

    if mode not in VALID_MUTE_MODES:
        return "timeout"

    return mode


async def set_mute_mode(guild_id, mode):

    mode = str(mode).lower().strip()

    if mode not in VALID_MUTE_MODES:
        raise ValueError(
            "Режим должен быть timeout или role."
        )

    return await update_guild_settings(guild_id, {
        "mute_mode": mode
    })


# =====================================
# MUTE ROLE SETTINGS
# =====================================

async def get_mute_role(guild_id):

    settings = await get_guild_settings(guild_id)

    return settings.get("mute_role_id")


async def set_mute_role(guild_id, role_id):

    return await update_guild_settings(guild_id, {
        "mute_role_id": str(role_id)
    })


async def remove_mute_role(guild_id):

    settings = await get_guild_settings(guild_id)

    settings.pop("mute_role_id", None)

    def query():
        return supabase.table("guild_settings").upsert({
            "guild_id": str(guild_id),
            "settings": settings
        }, on_conflict="guild_id").execute().data

    await run_query(query)

    return settings