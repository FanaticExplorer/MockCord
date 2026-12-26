import asyncio
import contextvars
import threading
import time

import discord
import pytest
from discord.ext import tasks

import mockcord
from mockcord import _runtime


async def test_pycord_on_ready_suspensions_preserve_context_and_survive_restart():
    bot = discord.Bot(intents=discord.Intents.none())
    observed: list[str] = []
    var: contextvars.ContextVar[str] = contextvars.ContextVar("mockcord_pycord_startup")

    @bot.event
    async def on_ready():
        var.set("before-await")
        await asyncio.sleep(0.01)
        observed.append(var.get())
        var.set("after-await")
        await asyncio.sleep(0.01)
        observed.append(var.get())

    async with mockcord.run(bot) as env:
        env.create_guild()
        assert observed == ["before-await", "after-await"]
        replacement = discord.Bot(intents=discord.Intents.none())
        replacement.add_listener(on_ready, "on_ready")
        await env.restart_bot(replacement)
        assert observed == ["before-await", "after-await", "before-await", "after-await"]


async def test_pycord_failed_start_restores_hooks_and_allows_new_environment():
    loop = asyncio.get_running_loop()
    originals = (
        loop.create_task,
        loop.call_later,
        loop.call_soon,
        time.monotonic,
        discord.utils.datetime,
    )
    env = mockcord.Env(
        discord.Bot(intents=discord.Intents(guilds=True, members=True)),
        approved_intents=discord.Intents.none(),
    )
    with pytest.raises(discord.PrivilegedIntentsRequired):
        await env.start()
    assert not env._started
    assert (
        loop.create_task,
        loop.call_later,
        loop.call_soon,
        time.monotonic,
        discord.utils.datetime,
    ) == originals
    async with mockcord.run(discord.Bot(intents=discord.Intents.none())) as next_env:
        assert next_env.bot.is_ready()


async def test_pycord_failed_restart_restores_hooks_and_releases_loop():
    loop = asyncio.get_running_loop()
    originals = (
        loop.create_task,
        loop.call_later,
        loop.call_soon,
        time.monotonic,
        discord.utils.datetime,
    )
    env = mockcord.Env(
        discord.Bot(intents=discord.Intents.none()),
        approved_intents=discord.Intents.none(),
    )
    await env.start()
    with pytest.raises(discord.PrivilegedIntentsRequired):
        await env.restart_bot(discord.Bot(intents=discord.Intents(guilds=True, members=True)))
    assert not env._started
    assert (
        loop.create_task,
        loop.call_later,
        loop.call_soon,
        time.monotonic,
        discord.utils.datetime,
    ) == originals
    async with mockcord.run(discord.Bot(intents=discord.Intents.none())) as replacement:
        assert replacement.bot.is_ready()


async def test_pycord_startup_owned_sleep_parks_and_is_cancelled_on_teardown():
    bot = discord.Bot(intents=discord.Intents.none())
    sleepers: list[asyncio.Task[None]] = []

    @bot.listen("on_ready")
    async def start_background_work():
        sleepers.append(asyncio.create_task(asyncio.sleep(3600)))

    async with mockcord.run(bot) as env:
        env.create_guild()
        assert len(sleepers) == 1
        assert not sleepers[0].done()
    assert sleepers[0].cancelled()


async def test_pycord_startup_tasks_loop_interval_is_virtual_only():
    ran: list[str] = []
    bot = discord.Bot(intents=discord.Intents.none())

    @tasks.loop(seconds=30)
    async def ticker():
        ran.append("tick")

    @bot.listen("on_ready")
    async def start_ticker():
        ticker.start()

    started = time.monotonic()
    async with mockcord.run(bot, settle_timeout=60) as env:
        env.create_guild()
        await env.advance_time(30)
        assert time.monotonic() - started < 1.0
        assert len(ran) >= 2
        ticker.cancel()


async def test_pycord_failed_attach_retains_live_native_work_until_later_cleanup():
    loop = asyncio.get_running_loop()
    original = loop.run_in_executor
    release = threading.Event()
    entered = asyncio.Event()

    def worker():
        loop.call_soon_threadsafe(entered.set)
        assert release.wait(10)

    class BrokenLogin(discord.Bot):
        async def login(self, token):
            loop.run_in_executor(None, worker)
            await entered.wait()
            raise ValueError("failed startup")

    env = mockcord.Env(BrokenLogin(intents=discord.Intents.none()), settle_timeout=0.02)
    try:
        with pytest.raises(TimeoutError, match="native executor work remains tracked"):
            await env.start()
        assert env._work.executors
        assert loop.run_in_executor != original
        release.set()
        await env.settle(timeout=1)
        await env.shutdown()
        await env.shutdown()
        assert loop.run_in_executor == original
        env.bot = discord.Bot(intents=discord.Intents.none())
        await env.start()
        assert env.bot.is_ready()
    finally:
        release.set()
        await env.shutdown()


async def test_pycord_custom_executor_override_routes_startup_work_with_bot_ownership():
    loop = asyncio.get_running_loop()
    original = loop.run_in_executor
    calls = []
    observed = []
    returned = []
    startup_results = []
    startup_scopes = []

    def custom(executor, func, *args):
        calls.append(func)
        caller = original(executor, func, *args)
        caller.add_done_callback(lambda done: observed.append(done.result()))
        returned.append(caller)
        return caller

    bot = discord.Bot(intents=discord.Intents.none())

    @bot.listen("on_ready")
    async def submit_during_startup():
        def worker():
            scope = _runtime._BOT_SCOPE.get()
            startup_scopes.append(scope)
            assert scope is not None
            assert scope[0]._work.executors
            return "startup"

        startup_results.append(await loop.run_in_executor(None, worker))

    def unowned():
        assert _runtime._BOT_SCOPE.get() is None
        return "unowned"

    loop.run_in_executor = custom
    try:
        async with mockcord.run(bot) as env:
            assert env.bot.is_ready()
            assert startup_results == ["startup"]
            assert startup_scopes == [(env, env._generation)]
            assert isinstance(calls[0], _runtime._ExecutorRecord)

            assert await loop.run_in_executor(None, unowned) == "unowned"
            assert calls[1] is unowned

            async def submit_owned():
                def worker():
                    assert _runtime._BOT_SCOPE.get() == (env, env._generation)
                    return "owned"

                return await loop.run_in_executor(None, worker)

            with env._bot_scope():
                task = asyncio.create_task(submit_owned())
            assert await task == "owned"
            assert isinstance(calls[2], _runtime._ExecutorRecord)
            await env.settle()
            assert observed == ["startup", "unowned", "owned"]
            assert len(calls) == 3
            assert returned[0].done() and returned[1].done() and returned[2].done()
            assert not env.errors
        assert loop.run_in_executor is custom
    finally:
        loop.run_in_executor = original
