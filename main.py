import os
import asyncio
import discord
from discord.ext import commands

TOKEN = os.getenv("DISCORD_TOKEN")
APOLOGY_ATTACHMENT_PATH = "were_sorry.png"  # change to your file (png/jpg/pdf)
# The message sent to users (invite appended automatically)
APOLOGY_MESSAGE = (
    "Hey there—this is an apology from the team. We messed up banning you earlier. "
    "You’ve been unbanned. If you’d like, you can rejoin with this invite:\n{invite}\n\n"
    "We’re sorry for the hassle."
)

# --- Intents ---
intents = discord.Intents.default()
# We don't need privileged member intents for unban; bans are fetched via guild.bans()
bot = commands.Bot(command_prefix="!", intents=intents)

def _attachment():
    if os.path.isfile(APOLOGY_ATTACHMENT_PATH):
        return discord.File(APOLOGY_ATTACHMENT_PATH)
    return None

@bot.event
async def on_ready():
    print(f"Logged in as {bot.user} (ID: {bot.user.id})")
    print("Use !massunban to run the process.")

# Permission gate: caller must have ban_members in this guild
@bot.command(name="massunban")
@commands.has_permissions(ban_members=True)
@commands.guild_only()
async def mass_unban(ctx, channel_id: int = None):
    """
    Unban all banned users in this server and try to DM them an apology + invite.
    Optional: !massunban <channel_id> (to create invite from a specific channel)
    Otherwise, invite is created from ctx.channel.
    """
    guild: discord.Guild = ctx.guild

    # Resolve channel for invite creation
    if channel_id is not None:
        channel = guild.get_channel(channel_id)
        if channel is None or not isinstance(channel, (discord.TextChannel, discord.VoiceChannel, discord.StageChannel, discord.ForumChannel)):
            await ctx.reply("Invalid channel_id. Provide a text/voice/stage/forum channel ID.")
            return
    else:
        channel = ctx.channel

    # Create a never-expiring, unlimited-use invite
    try:
        invite = await channel.create_invite(max_age=0, max_uses=0, unique=True, reason=f"Mass unban invite by {ctx.author}")
    except discord.Forbidden:
        await ctx.reply("I can’t create an invite in that channel. Check my permissions.")
        return
    except Exception as e:
        await ctx.reply(f"Failed to create invite: {e}")
        return

    await ctx.reply(f"Starting mass unban… Invite: {invite}")

    # Fetch all bans
    try:
        bans = await guild.bans()  # returns list[discord.BanEntry]
    except discord.Forbidden:
        await ctx.send("I don’t have permission to view bans.")
        return

    if not bans:
        await ctx.send("No banned users found. 🎉")
        return

    file = _attachment()
    success_unbans = 0
    dm_success = 0
    dm_fail = 0

    # Discord rate limits exist. We'll pace ourselves.
    for entry in bans:
        user: discord.User = entry.user
        # Unban
        try:
            await guild.unban(user, reason=f"Mass unban by {ctx.author}")
            success_unbans += 1
        except discord.Forbidden:
            await ctx.send(f"Permission error unbanning {user} ({user.id}). Skipping.")
            await asyncio.sleep(1.5)
            continue
        except discord.HTTPException as e:
            await ctx.send(f"HTTP error unbanning {user} ({user.id}): {e}. Skipping.")
            await asyncio.sleep(1.5)
            continue

        # Try to DM apology + invite
        try:
            dm = await user.create_dm()
            content = APOLOGY_MESSAGE.format(invite=str(invite))
            if file:
                # Reopen file handle for each send to avoid 'read closed file'
                with open(APOLOGY_ATTACHMENT_PATH, "rb") as fh:
                    await dm.send(content=content, file=discord.File(fh, filename=os.path.basename(APOLOGY_ATTACHMENT_PATH)))
            else:
                await dm.send(content=content)
            dm_success += 1
        except discord.Forbidden:
            # Can't DM this user (no mutual guilds or DMs closed). Not your fault.
            dm_fail += 1
        except discord.HTTPException as e:
            dm_fail += 1
            # Optional: log errors somewhere persistent

        # Friendly pacing to avoid hammering the API
        await asyncio.sleep(1.25)

    await ctx.send(
        f"Done.\n"
        f"Unbanned: {success_unbans}/{len(bans)}\n"
        f"DMs sent: {dm_success}\n"
        f"DMs failed (no mutuals/closed DMs): {dm_fail}\n"
        f"Invite used: {invite}"
    )

@mass_unban.error
async def mass_unban_error(ctx, error):
    if isinstance(error, commands.MissingPermissions):
        await ctx.reply("You need the **Ban Members** permission to run this.")
    else:
        await ctx.reply(f"Error: {error}")

if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit("Set DISCORD_TOKEN environment variable first.")
    bot.run(TOKEN)
