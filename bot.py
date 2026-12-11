import discord
from discord.ext import commands
from discord import app_commands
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
        print(f"Ошибка синхронизации: {error}")


@bot.tree.command(
    name="warn",
    description="Выдать предупреждение участнику"
)
@app_commands.describe(
    member="Участник, которому выдаётся предупреждение",
    reason="Причина предупреждения"
)
@app_commands.checks.has_permissions(moderate_members=True)
async def warn(
    interaction: discord.Interaction,
    member: discord.Member,
    reason: str
):
    if member.bot:
        await interaction.response.send_message(
            "Нельзя выдать предупреждение боту.",
            ephemeral=True
        )
        return

    if member.id == interaction.user.id:
        await interaction.response.send_message(
            "Нельзя выдать предупреждение самому себе.",
            ephemeral=True
        )
        return

    if member.top_role >= interaction.user.top_role and interaction.guild.owner_id != interaction.user.id:
        await interaction.response.send_message(
            "Нельзя выдать предупреждение участнику с равной или более высокой ролью.",
            ephemeral=True
        )
        return

    embed = discord.Embed(
        title="⚠️ Новое предупреждение",
        color=discord.Color.orange()
    )

    embed.add_field(name="Участник", value=member.mention)
    embed.add_field(name="Модератор", value=interaction.user.mention)
    embed.add_field(name="Причина", value=reason, inline=False)

    embed.set_footer(text="Social Universe Moderation")

    await interaction.response.send_message(embed=embed)


@warn.error
async def warn_error(
    interaction: discord.Interaction,
    error: app_commands.AppCommandError
):
    if isinstance(error, app_commands.MissingPermissions):
        message = "У тебя нет прав на выдачу предупреждений."
    else:
        message = "Произошла ошибка при выполнении команды."

    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(
            message,
            ephemeral=True
        )


bot.run(TOKEN)