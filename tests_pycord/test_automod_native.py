import discord

import mockcord


def _keyword_rule(name="No badwords", keywords=None):
    return dict(
        name=name,
        event_type=discord.AutoModEventType.message_send,
        trigger_type=discord.AutoModTriggerType.keyword,
        trigger_metadata=discord.AutoModTriggerMetadata(keyword_filter=keywords or ["badword"]),
        actions=[
            discord.AutoModAction(
                discord.AutoModActionType.block_message,
                discord.AutoModActionMetadata(custom_message="blocked"),
            )
        ],
        enabled=True,
    )


async def test_pycord_auto_moderation_rule_lifecycle_and_blocking():
    intents = discord.Intents.default()
    intents.message_content = True
    bot = discord.Bot(intents=intents)

    async with mockcord.run(bot) as env:
        handle = env.create_guild()
        channel = handle.create_text_channel("general")
        alice = handle.add_member(env.create_user("alice"))
        guild = bot.get_guild(handle.id)
        rule = await guild.create_auto_moderation_rule(**_keyword_rule())
        await env.settle()

        assert "AUTO_MODERATION_RULE_CREATE" in env.transcript()
        assert rule.id in env.backend.get_guild(handle.id).auto_mod_rules
        listed = await guild.fetch_auto_moderation_rules()
        assert [item.name for item in listed] == ["No badwords"]
        fetched = await guild.fetch_auto_moderation_rule(rule.id)
        assert fetched.trigger_metadata.keyword_filter == ["badword"]

        await alice.send(channel, "a clean message")
        await alice.send(channel, "this contains a badword")
        await env.settle()
        assert [message.content for message in channel.history()] == ["a clean message"]
        assert "AUTO_MODERATION_ACTION_EXECUTION" in env.transcript()

        await guild.delete_auto_moderation_rule(rule.id)
        await env.settle()
        assert rule.id not in env.backend.get_guild(handle.id).auto_mod_rules
        assert "AUTO_MODERATION_RULE_DELETE" in env.transcript()


async def test_pycord_auto_moderation_edit_and_detached_inputs():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        handle = env.create_guild()
        handle.create_text_channel("general")
        guild = bot.get_guild(handle.id)
        keywords = ["original"]
        rule = await guild.create_auto_moderation_rule(**_keyword_rule(keywords=keywords))
        keywords[:] = ["changed"]
        await rule.edit(name="Renamed", enabled=False)
        await env.settle()
        fresh = await guild.fetch_auto_moderation_rule(rule.id)
        assert fresh.name == "Renamed"
        assert fresh.enabled is False
        assert fresh.trigger_metadata.keyword_filter == ["original"]
        assert env.backend.get_auto_mod_rule(handle.id, rule.id).exempt_channels == []


async def test_pycord_auto_moderation_keyword_forms():
    intents = discord.Intents.default()
    intents.message_content = True
    bot = discord.Bot(intents=intents)
    async with mockcord.run(bot) as env:
        handle = env.create_guild()
        channel = handle.create_text_channel("general")
        alice = handle.add_member(env.create_user("alice"))
        guild = bot.get_guild(handle.id)
        await guild.create_auto_moderation_rule(**_keyword_rule(keywords=["spam"]))
        await alice.send(channel, "delicious spammer recipe")
        await alice.send(channel, "this is spam")
        await env.settle()
        assert [m.content for m in channel.history()] == ["delicious spammer recipe"]


async def test_pycord_auto_moderation_mention_spam():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        handle = env.create_guild()
        channel = handle.create_text_channel("general")
        alice = handle.add_member(env.create_user("alice"))
        bob = handle.add_member(env.create_user("bob"))
        guild = bot.get_guild(handle.id)
        await guild.create_auto_moderation_rule(
            name="Mention limit",
            event_type=discord.AutoModEventType.message_send,
            trigger_type=discord.AutoModTriggerType.mention_spam,
            trigger_metadata=discord.AutoModTriggerMetadata(mention_total_limit=2),
            actions=[
                discord.AutoModAction(
                    discord.AutoModActionType.block_message, discord.AutoModActionMetadata()
                )
            ],
            enabled=True,
        )
        await alice.send(
            channel, f"{alice.mention} {bob.mention} {env.guild.add_member(env.create_user('carol')).mention}"
        )
        await env.settle()
        assert channel.history() == []
        assert "AUTO_MODERATION_ACTION_EXECUTION" in env.transcript()
