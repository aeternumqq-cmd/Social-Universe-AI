
import os
from dotenv import load_dotenv

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN")

SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_SECRET_KEY")

if not TOKEN:
    raise RuntimeError("Не найден DISCORD_TOKEN")

if not SUPABASE_URL:
    raise RuntimeError("Не найден SUPABASE_URL")

if not SUPABASE_KEY:
    raise RuntimeError("Не найден SUPABASE_SECRET_KEY")

