import asyncio
import logging
from datetime import datetime, timezone

from supabase import create_client
from config import SUPABASE_URL, SUPABASE_KEY


# ============================================================
# DATABASE CONNECTION
# ============================================================

supabase = create_client(SUPABASE_URL, SUPABASE_KEY)

logger = logging.getLogger("SocialUniverseBot.database")


async def run_query(function):
    return await asyncio.to_thread(function)


def log_database_error(error):
    logger.error("Ошибка базы данных Supabase: %s", error)


def now_iso():
    return datetime.now(timezone.utc).isoformat()


# ============================================================
# TABLE CHECKS
# ============================================================

async def check_role_levels_table():
    try:
        def query():
            return (
                supabase.table("role_levels")
                .select("guild_id")
                .limit(1)
                .execute()
            )

        await run_query(query)
        logger.info("Таблица role_levels доступна.")
        return True

    except Exception as error:
        log_database_error(error)
        return False


# ============================================================
# WARNINGS
# ============================================================

async def add_warning(guild_id, user_id, moderator_id, reason):
    payload = {
        "guild_id": str(guild_id),
        "user_id": str(user_id),
        "moderator_id": str(moderator_id),
        "reason": reason,
        "active": True,
    }

    def query():
        return supabase.table("warnings").insert(payload).execute().data

    return await run_query(query)


async def get_warnings(guild_id, user_id):
    def query():
        return (
            supabase.table("warnings")
            .select("*")
            .eq("guild_id", str(guild_id))
            .eq("user_id", str(user_id))
            .eq("active", True)
            .order("created_at", desc=True)
            .execute()
            .data
        )

    return await run_query(query)


async def remove_warning(guild_id, warning_id):
    def query():
        return (
            supabase.table("warnings")
            .update({"active": False})
            .eq("guild_id", str(guild_id))
            .eq("id", warning_id)
            .execute()
            .data
        )

    return await run_query(query)


async def clear_warnings(guild_id, user_id):
    def query():
        return (
            supabase.table("warnings")
            .update({"active": False})
            .eq("guild_id", str(guild_id))
            .eq("user_id", str(user_id))
            .eq("active", True)
            .execute()
            .data
        )

    return await run_query(query)


# ============================================================
# MUTES
# ============================================================

async def add_mute(
    guild_id,
    user_id,
    moderator_id,
    reason,
    expires_at=None,
    mute_mode="timeout",
):
    if mute_mode not in ("timeout", "role"):
        raise ValueError("Недопустимый режим мута.")

    payload = {
        "guild_id": str(guild_id),
        "user_id": str(user_id),
        "moderator_id": str(moderator_id),
        "reason": reason,
        "expires_at": expires_at,
        "active": True,
        "mute_mode": mute_mode,
    }

    def query():
        return supabase.table("mutes").insert(payload).execute().data

    return await run_query(query)


async def get_active_mutes(guild_id):
    def query():
        return (
            supabase.table("mutes")
            .select("*")
            .eq("guild_id", str(guild_id))
            .eq("active", True)
            .order("created_at", desc=True)
            .execute()
            .data
        )

    return await run_query(query)


async def has_active_mute(guild_id, user_id):
    def query():
        return (
            supabase.table("mutes")
            .select("id")
            .eq("guild_id", str(guild_id))
            .eq("user_id", str(user_id))
            .eq("active", True)
            .limit(1)
            .execute()
            .data
        )

    result = await run_query(query)
    return bool(result)


async def get_expired_mutes():
    current_time = now_iso()

    def query():
        return (
            supabase.table("mutes")
            .select("*")
            .eq("active", True)
            .not_.is_("expires_at", "null")
            .lte("expires_at", current_time)
            .execute()
            .data
        )

    return await run_query(query)


async def end_mute(guild_id, user_id, mute_id=None):
    def query():
        request = (
            supabase.table("mutes")
            .update({"active": False})
            .eq("guild_id", str(guild_id))
            .eq("user_id", str(user_id))
            .eq("active", True)
        )

        if mute_id is not None:
            request = request.eq("id", mute_id)

        return request.execute().data

    return await run_query(query)


async def get_mute_mode(guild_id):
    settings = await get_guild_settings(guild_id)
    mode = settings.get("mute_mode", "timeout")

    if mode not in ("timeout", "role"):
        return "timeout"

    return mode


async def set_mute_mode(guild_id, mode):
    if mode not in ("timeout", "role"):
        raise ValueError("Недопустимый режим мута.")

    return await update_guild_settings(
        guild_id,
        {"mute_mode": mode},
    )


# ============================================================
# BANS
# ============================================================

async def add_ban(
    guild_id,
    user_id,
    moderator_id,
    reason,
    expires_at=None,
):
    payload = {
        "guild_id": str(guild_id),
        "user_id": str(user_id),
        "moderator_id": str(moderator_id),
        "reason": reason,
        "expires_at": expires_at,
        "active": True,
    }

    def query():
        return supabase.table("bans").insert(payload).execute().data

    return await run_query(query)


async def get_active_bans(guild_id):
    def query():
        return (
            supabase.table("bans")
            .select("*")
            .eq("guild_id", str(guild_id))
            .eq("active", True)
            .order("created_at", desc=True)
            .execute()
            .data
        )

    return await run_query(query)


async def get_expired_bans():
    current_time = now_iso()

    def query():
        return (
            supabase.table("bans")
            .select("*")
            .eq("active", True)
            .not_.is_("expires_at", "null")
            .lte("expires_at", current_time)
            .execute()
            .data
        )

    return await run_query(query)


async def end_ban(guild_id, user_id, ban_id=None):
    def query():
        request = (
            supabase.table("bans")
            .update({"active": False})
            .eq("guild_id", str(guild_id))
            .eq("user_id", str(user_id))
            .eq("active", True)
        )

        if ban_id is not None:
            request = request.eq("id", ban_id)

        return request.execute().data

    return await run_query(query)


# ============================================================
# MODERATION LOGS
# ============================================================

async def add_modlog(
    guild_id,
    moderator_id,
    target_user_id,
    action,
    reason,
):
    payload = {
        "guild_id": str(guild_id),
        "moderator_id": str(moderator_id),
        "target_user_id": str(target_user_id),
        "action": action,
        "reason": reason,
    }

    def query():
        return (
            supabase.table("moderation_logs")
            .insert(payload)
            .execute()
            .data
        )

    return await run_query(query)


async def get_modlogs(guild_id, limit=20):
    def query():
        return (
            supabase.table("moderation_logs")
            .select("*")
            .eq("guild_id", str(guild_id))
            .order("created_at", desc=True)
            .limit(limit)
            .execute()
            .data
        )

    return await run_query(query)


# ============================================================
# ROLE ACCESS LEVELS
# ============================================================

async def get_role_levels(guild_id):
    def query():
        return (
            supabase.table("role_levels")
            .select("*")
            .eq("guild_id", str(guild_id))
            .execute()
            .data
        )

    return await run_query(query)


async def set_role_level(guild_id, role_id, access_level):
    payload = {
        "guild_id": str(guild_id),
        "role_id": str(role_id),
        "access_level": int(access_level),
    }

    def query():
        return (
            supabase.table("role_levels")
            .upsert(
                payload,
                on_conflict="guild_id,role_id",
            )
            .execute()
            .data
        )

    return await run_query(query)


async def remove_role_level(guild_id, role_id):
    def query():
        return (
            supabase.table("role_levels")
            .delete()
            .eq("guild_id", str(guild_id))
            .eq("role_id", str(role_id))
            .execute()
            .data
        )

    return await run_query(query)


# ============================================================
# COMMAND ACCESS LEVELS
# ============================================================

async def get_command_levels(guild_id):
    def query():
        return (
            supabase.table("command_levels")
            .select("*")
            .eq("guild_id", str(guild_id))
            .execute()
            .data
        )

    return await run_query(query)


async def set_command_level(guild_id, command_name, required_level):
    payload = {
        "guild_id": str(guild_id),
        "command_name": command_name,
        "required_level": int(required_level),
    }

    def query():
        return (
            supabase.table("command_levels")
            .upsert(
                payload,
                on_conflict="guild_id,command_name",
            )
            .execute()
            .data
        )

    return await run_query(query)


# ============================================================
# GUILD SETTINGS
# ============================================================

async def get_guild_settings(guild_id):
    def query():
        return (
            supabase.table("guild_settings")
            .select("settings")
            .eq("guild_id", str(guild_id))
            .limit(1)
            .execute()
            .data
        )

    result = await run_query(query)

    if not result:
        return {}

    settings = result[0].get("settings")
    return settings if isinstance(settings, dict) else {}


async def update_guild_settings(guild_id, new_settings):
    current_settings = await get_guild_settings(guild_id)
    current_settings.update(new_settings)

    payload = {
        "guild_id": str(guild_id),
        "settings": current_settings,
    }

    def query():
        return (
            supabase.table("guild_settings")
            .upsert(payload, on_conflict="guild_id")
            .execute()
            .data
        )

    return await run_query(query)


# ============================================================
# MUTE ROLE SETTINGS
# ============================================================

async def get_mute_role(guild_id):
    settings = await get_guild_settings(guild_id)
    role_id = settings.get("mute_role_id")

    if not role_id:
        return None

    try:
        return int(role_id)
    except (TypeError, ValueError):
        return None


async def set_mute_role(guild_id, role_id):
    return await update_guild_settings(
        guild_id,
        {"mute_role_id": str(role_id)},
    )


async def remove_mute_role(guild_id):
    return await update_guild_settings(
        guild_id,
        {"mute_role_id": None},
    )