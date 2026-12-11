import discord
from discord.ext import commands
from config import TOKEN

intents = discord.Intents.default()
intents.members = True

bot = commands.Bot(
    command_prefix="!",
    intents=intents
)

@bot.event
async def on_ready():
    print(f"Social Universe Bot запущен: {bot.user}")

    try:
        await bot.tree.sync()
        print("Slash-команды синхронизированы!")
    except Exception as error:
        print(f"Ошибка: {error}")

bot.run(TOKEN)
