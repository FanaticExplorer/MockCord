import discord
import pytest

import mockcord


async def test_cdn_faults_apply_to_read_and_to_file_then_expire(env, channel, alice):
    message = await alice.send(channel, "file", attachments=[("note.txt", b"hello")])
    attachment = message.attachments[0]
    env.inject_cdn_error("*/note.txt", status=403, code=50013, message="denied", times=2)

    with pytest.raises(discord.Forbidden) as first:
        await attachment.read()
    assert (first.value.status, first.value.code, first.value.text) == (403, 50013, "denied")
    with pytest.raises(discord.Forbidden):
        await attachment.to_file(use_cached=True)
    assert await attachment.read() == b"hello"
    file = await attachment.to_file()
    try:
        assert file.fp.read() == b"hello"
    finally:
        file.close()


@pytest.mark.parametrize(("status", "error"), [(404, discord.NotFound), (500, discord.HTTPException)])
async def test_cdn_fault_status_and_persistence(env, channel, alice, status, error):
    message = await alice.send(channel, "file", attachments=[("note.txt", b"hello")])
    attachment = message.attachments[0]
    env.inject_cdn_error(attachment.url, status=status, times=None)
    for _ in range(2):
        with pytest.raises(error) as failure:
            await attachment.read()
        assert failure.value.status == status


async def test_cdn_matching_and_rest_faults_are_independent(env, channel, alice):
    message = await alice.send(channel, "file", attachments=[("note.txt", b"hello")])
    attachment = message.attachments[0]
    env.inject_cdn_error("*/other.txt", status=404)
    env.inject_error("GET", "*", status=500)
    before = len(env.http_requests)
    assert await attachment.read() == b"hello"
    assert len(env.http_requests) == before
    cached_channel = env.bot.get_channel(channel.id)
    assert cached_channel is not None
    with pytest.raises(discord.HTTPException) as failure:
        await cached_channel.fetch_message(message.id)
    assert failure.value.status == 500
    env.inject_cdn_error(attachment.url, status=404)
    with pytest.raises(discord.NotFound):
        await attachment.read()
    assert await attachment.read() == b"hello"


async def test_cdn_faults_are_per_environment():
    async with mockcord.run(discord.Bot()) as first:
        first.inject_cdn_error("*", status=403, times=None)
        with pytest.raises(discord.Forbidden):
            await first.bot.http.get_from_cdn("https://example.invalid/file")
    async with mockcord.run(discord.Bot()) as second:
        with pytest.raises(discord.NotFound):
            await second.bot.http.get_from_cdn("https://example.invalid/file")


async def test_cdn_faults_keep_order_and_remaining_counts_across_restart(env, channel, alice):
    from fixtures.sample_bot import create_bot

    message = await alice.send(channel, "file", attachments=[("note.txt", b"hello")])
    url = message.attachments[0].url
    env.inject_cdn_error("*/note.txt", status=404, times=2)
    env.inject_cdn_error(url, status=403, times=1)

    with pytest.raises(discord.NotFound):
        await message.attachments[0].read()
    await env.restart_bot(create_bot())
    cached_channel = env.bot.get_channel(channel.id)
    assert cached_channel is not None
    restored = await cached_channel.fetch_message(message.id)
    attachment = restored.attachments[0]
    with pytest.raises(discord.NotFound):
        await attachment.read()
    with pytest.raises(discord.Forbidden):
        await attachment.read()
    assert await attachment.read() == b"hello"


@pytest.mark.parametrize("url", [None, 42, "", "  "])
async def test_cdn_fault_rejects_invalid_url_patterns(env, url):
    with pytest.raises(ValueError, match="non-empty string pattern"):
        env.inject_cdn_error(url)
    assert not env.backend.cdn_faults


@pytest.mark.parametrize("status", [None, "500", 500.0, True, 200, 399, 600])
async def test_cdn_fault_rejects_invalid_status(env, status):
    with pytest.raises(ValueError, match="integer from 400 to 599"):
        env.inject_cdn_error("*", status=status)
    assert not env.backend.cdn_faults


@pytest.mark.parametrize("times", [0, -1, True, 1.5])
async def test_cdn_fault_rejects_invalid_counts(env, times):
    with pytest.raises(ValueError, match="positive integer"):
        env.inject_cdn_error("*", times=times)
