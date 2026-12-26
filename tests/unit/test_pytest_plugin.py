"""Cover mockcord's own pytest plugin by running a sub-pytest with ``pytester``.

The rest of the suite uses a hand-rolled ``env`` fixture, so the shipped
``mockcord_env`` fixture, the ``mockcord`` marker, the missing-``mockcord_bot``
guard, and the failing-test transcript hook are only exercised here.
"""

from __future__ import annotations

_BOT_CONFTEST = """
import pytest
import discord
import asyncio
from discord.ext import commands


@pytest.fixture
def mockcord_bot():
    intents = discord.Intents.all()
    return commands.Bot(command_prefix="!", intents=intents, loop=asyncio.new_event_loop())
"""


def test_mockcord_env_fixture_and_transcript_hook(pytester):
    pytester.makeconftest(_BOT_CONFTEST)
    pytester.makepyfile(
        """
        import pytest


        @pytest.mark.mockcord(strict_sync=False)
        async def test_default_detached_error_observations(mockcord_env):
            saved = mockcord_env.errors
            saved.append(RuntimeError("only in the snapshot"))
            assert mockcord_env.errors == []


        async def test_failure_attaches_transcript(mockcord_env):
            mockcord_env.create_guild()
            raise AssertionError("boom")
        """
    )
    result = pytester.runpytest(
        "-o",
        "asyncio_mode=auto",
        "-o",
        "asyncio_default_fixture_loop_scope=function",
        "-p",
        "no:cacheprovider",
    )
    result.assert_outcomes(passed=1, failed=1)
    # The failing test's report carries the env transcript section.
    result.stdout.fnmatch_lines(["*mockcord transcript*"])


def test_missing_mockcord_bot_fixture_raises_usage_error(pytester):
    # No conftest defining mockcord_bot: requesting mockcord_env must fail loudly
    # with a helpful UsageError rather than a cryptic fixture error.
    pytester.makepyfile(
        """
        async def test_needs_bot(mockcord_env):
            pass
        """
    )
    result = pytester.runpytest(
        "-o",
        "asyncio_mode=auto",
        "-o",
        "asyncio_default_fixture_loop_scope=function",
        "-p",
        "no:cacheprovider",
    )
    result.assert_outcomes(errors=1)
    result.stdout.fnmatch_lines(["*Define a `mockcord_bot` fixture*"])
