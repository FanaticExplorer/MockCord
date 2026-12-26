import discord
import pytest

import mockcord


async def test_pycord_option_values_reject_unknown_wrong_choice_and_missing():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.slash_command(description="Validate invocation inputs")
    async def echo(
        ctx,
        text: str,
        mode: discord.Option(str, choices=["loud", "quiet"]),
    ):
        await ctx.respond(f"{mode}:{text}")

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        with pytest.raises(mockcord.SetupError):
            await alice.slash(channel, "echo", text="hi", mode="loud", extra="x")
        with pytest.raises(mockcord.SetupError):
            await alice.slash(channel, "echo", text="hi", mode="whisper")
        with pytest.raises(mockcord.SetupError):
            await alice.slash(channel, "echo", text="hi")
        result = await alice.slash(channel, "echo", text="hello", mode="quiet")
        assert result.response.content == "quiet:hello"


async def test_pycord_callback_error_is_wrapped_and_captured():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.slash_command(description="Raises an error")
    async def restricted(ctx):
        raise ValueError("fidelity failure")

    async with mockcord.run(bot, check_errors=False) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        await alice.slash(channel, "restricted")
        assert any(isinstance(getattr(error, "original", None), ValueError) for error in env.errors)


async def test_pycord_attachment_option_resolves_uploaded_file():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.slash_command(description="Read uploaded attachment")
    async def upload(ctx, attachment: discord.Attachment):
        data = await attachment.read()
        await ctx.respond(f"{attachment.filename}:{data.decode()}")

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        result = await alice.slash(channel, "upload", attachment=("greeting.txt", b"hello"))
        assert result.response.content == "greeting.txt:hello"


async def test_pycord_numeric_range_validation():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.slash_command(description="Bounded number")
    async def bounded(ctx, limit: discord.Option(int, min_value=1, max_value=10)):
        await ctx.respond(str(limit))

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        with pytest.raises(mockcord.OptionError) as error:
            await alice.slash(channel, "bounded", limit=0)
        assert error.value.code == "option-range"
        assert error.value.option == "limit"
