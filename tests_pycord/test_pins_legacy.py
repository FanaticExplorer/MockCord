import discord

import mockcord


async def test_pycord_channel_pins_uses_legacy_endpoint():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        role = guild.create_role("pinners", permissions=discord.Permissions(pin_messages=True))
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"), roles=[role])
        sent = await alice.send(channel, "pin me")
        await alice.set_pinned(sent, True)

        pinned = await bot.http.legacy_pins_from(channel.id)
        assert [item["id"] for item in pinned] == [str(sent.id)]
        assert pinned[0]["content"] == "pin me"
        assert any(
            request.method == "GET" and request.path == f"/channels/{channel.id}/pins"
            for request in env.http_requests
        )
