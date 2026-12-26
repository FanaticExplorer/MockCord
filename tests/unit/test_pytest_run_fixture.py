import pytest
from packaging.version import Version
from pytest_asyncio import __version__ as pytest_asyncio_version


@pytest.mark.skipif(
    Version(pytest_asyncio_version) < Version("0.25"),
    reason="pytest-asyncio before 0.25 does not preserve fixture context across yield",
)
def test_run_context_manager_in_async_fixture(pytester):
    pytester.makeconftest(
        """
        import contextvars
        from pathlib import Path

        import discord
        import mockcord
        import pytest_asyncio

        marker = contextvars.ContextVar("fixture_marker", default=None)

        @pytest_asyncio.fixture
        async def world():
            token = marker.set("fixture")
            bot = discord.Bot(intents=discord.Intents.all())

            @bot.listen("on_member_join")
            async def fail_on_join(member):
                if member.name == "fail":
                    raise RuntimeError("fixture bot failed")

            try:
                async with mockcord.run(bot) as env:
                    yield env
            finally:
                marker.reset(token)
                with Path("finalized").open("a") as out:
                    print("done", file=out)
        """
    )
    pytester.makepyfile(
        """
        import discord
        import mockcord
        from conftest import marker

        async def test_fixture(world):
            assert marker.get() == "fixture"
            assert discord.utils.utcnow() == world.now()
            await world.settle()

        async def test_uninspected_bot_error(world):
            guild = world.create_guild()
            guild.add_member(world.create_user("fail"))
            await world.settle()

        async def test_direct_context_manager():
            async with mockcord.run(discord.Bot(intents=discord.Intents.default())) as env:
                assert discord.utils.utcnow() == env.now()
        """
    )
    result = pytester.runpytest_subprocess(
        "-o",
        "asyncio_mode=auto",
        "-o",
        "asyncio_default_fixture_loop_scope=function",
    )
    result.assert_outcomes(passed=3, errors=1)
    result.stdout.fnmatch_lines(["*RuntimeError: fixture bot failed*"])
    assert (pytester.path / "finalized").read_text().splitlines() == ["done", "done"]
