"""Every touch of a private Pycord API, quarantined in one module.

If a Pycord release changes one of these internals, the import-time
self-check below fails with a clear message instead of users' tests breaking
mysteriously. Keep this inventory in sync with what the framework touches.
"""

from __future__ import annotations

import asyncio
import asyncio.timeouts
import datetime as _datetime
import inspect
import sys
import threading
import time as _time
from collections.abc import Callable, Collection
from contextlib import contextmanager
from contextvars import ContextVar
from types import ModuleType
from typing import Any

import discord
from discord.bot import BotBase
from discord.context_managers import Typing
from discord.ext import commands as _commands
from discord.ext import tasks as _ext_tasks
from discord.gateway import DiscordWebSocket
from discord.http import HTTPClient
from discord.interactions import _InteractionMessageState
from discord.state import ChunkRequest, ConnectionState
from discord.ui import view as _view
from discord.ui.select import Select as _Select
from discord.webhook.async_ import AsyncWebhookAdapter, _WebhookState, async_context

from .backend.errors import SetupError

_simulated_interaction = ContextVar("mockcord_simulated_interaction", default=False)
_select_patch_lock = threading.RLock()
_select_patch_users = 0
_select_original: property | None = None
_select_patch: property | None = None


def dm_user_select_values_compat():
    """Enable DM user-select resolution during this simulated interaction."""
    global _select_patch_users, _select_original, _select_patch
    with _select_patch_lock:
        if _select_patch_users == 0:
            original = _Select.values
            getter = original.fget
            assert getter is not None

            def values(item: Any) -> Any:
                return _values_with_dm_users(item, getter)

            _select_original = original
            _select_patch = property(values)
            setattr(_Select, "values", _select_patch)  # noqa: B010
        _select_patch_users += 1
        return _simulated_interaction.set(True)


def reset_dm_user_select_values_compat(token: Any) -> None:
    global _select_patch_users, _select_original, _select_patch
    with _select_patch_lock:
        _simulated_interaction.reset(token)
        _select_patch_users -= 1
        if _select_patch_users == 0:
            # Do not overwrite another library's replacement made during dispatch.
            if _Select.values is _select_patch:
                setattr(_Select, "values", _select_original)  # noqa: B010
            _select_original = None
            _select_patch = None


def _values_with_dm_users(item: Any, original: Callable[..., Any]) -> Any:
    interaction = getattr(item, "_interaction", None)
    if (
        not _simulated_interaction.get()
        or interaction is None
        or interaction.guild is not None
        or item.underlying.type is not discord.ComponentType.user_select
    ):
        return original(item)
    resolved = (interaction.data or {}).get("resolved", {}).get("users", {})
    return [
        discord.User(state=interaction._state, data=resolved[user_id])
        for user_id in item._selected_values
        if user_id in resolved
    ]


def listener_futures(client: discord.Client) -> list[Any]:
    """Every future registered by ``Client.wait_for`` (``Client._listeners``)."""
    listeners = getattr(client, "_listeners", None)
    return [fut for entries in (listeners or {}).values() for fut, _ in entries]


def capture_ui_errors(
    client: discord.Client,
    observe_error: Callable[[BaseException], None],
    record_unhandled: Callable[[BaseException], None],
) -> None:
    """Observe UI errors, distinguishing user handlers from SDK logging defaults."""
    store = get_state(client)._view_store
    add_view = _original_callback(store.add_view)

    def register(view: Any, message_id: int | None = None) -> None:
        original = _original_callback(view.on_error)

        async def on_error(*args: Any) -> None:
            error = args[0]
            observe_error(error)
            if getattr(original, "__func__", original) in (
                _view.BaseView.on_error,
                discord.ui.Modal.on_error,
            ):
                record_unhandled(error)
            await original(*args)

        on_error.__mockcord_original_callback__ = original
        on_error.__mockcord_error_observer__ = True
        view.on_error = on_error
        add_view(view, message_id)

    register.__mockcord_original_callback__ = add_view
    store.add_view = register

    modal_store = getattr(get_state(client), "_modal_store", None)
    if modal_store is not None:
        add_modal = _original_callback(modal_store.add_modal)

        def register_modal(modal: Any, user_id: int) -> None:
            original = _original_callback(modal.on_error)

            async def on_modal_error(error: BaseException, interaction: Any) -> None:
                observe_error(error)
                if getattr(original, "__func__", original) is discord.ui.Modal.on_error:
                    record_unhandled(error)
                await original(error, interaction)

            on_modal_error.__mockcord_original_callback__ = original
            on_modal_error.__mockcord_error_observer__ = True
            modal.on_error = on_modal_error
            add_modal(modal, user_id)

        register_modal.__mockcord_original_callback__ = add_modal
        modal_store.add_modal = register_modal


def prefix_error_has_handler(client: discord.Client, ctx: Any) -> bool:
    """Whether prefix error routing reaches a real user error handler."""
    command = ctx.command
    local = _original_callback(getattr(command, "on_error", None))
    if callable(local) and not getattr(local, "__mockcord_error_observer__", False):
        return True
    cog = ctx.cog
    if cog is not None:
        local = _commands.Cog._get_overridden_method(cog.cog_command_error)
        if local is not None:
            local = _original_callback(local)
            if not getattr(local, "__mockcord_error_observer__", False):
                return True
    global_handler = _original_callback(getattr(client, "on_command_error", None))
    if (
        callable(global_handler)
        and not getattr(global_handler, "__mockcord_error_observer__", False)
        and getattr(global_handler, "__func__", global_handler) is not _commands.Bot.on_command_error
    ):
        return True
    return any(
        callable(listener) and not getattr(listener, "__mockcord_error_observer__", False)
        for callback in getattr(client, "extra_events", {}).get("on_command_error", ())
        if not getattr(callback, "__mockcord_error_observer__", False)
        for listener in (_original_callback(callback),)
    )


def event_handler_registered(client: discord.Client, event_name: str) -> bool:
    """Whether a listener was registered through ``@client.listen`` for this event."""
    handlers = getattr(client, "_event_handlers", None)
    return bool(handlers and handlers.get(event_name))


def is_default_application_command_error(callback: Any) -> bool:
    """Whether the callback is Pycord's default application-command error handler."""
    return getattr(callback, "__func__", callback) is BotBase.on_application_command_error


def verify() -> None:
    """Sanity-check the Pycord internals this framework relies on."""
    if getattr(discord, "__title__", None) != "pycord" or not (
        (2, 8, 1) <= discord.version_info[:3] < (2, 9, 0)
    ):
        raise ImportError("mockcord requires Pycord >=2.8.1,<2.9")
    required = (
        (ConnectionState, "parse_ready"),
        (ConnectionState, "parse_message_create"),
        (ConnectionState, "parse_interaction_create"),
        (ConnectionState, "parse_guild_members_chunk"),
        (_view.ViewStore, "add_view"),
        (HTTPClient, "request"),
        (HTTPClient, "static_login"),
        (HTTPClient, "get_from_cdn"),
        (discord.Client, "_run_event"),
        (discord.Client, "_schedule_event"),
        (BotBase, "on_application_command_error"),
        (AsyncWebhookAdapter, "create_interaction_response"),
        (AsyncWebhookAdapter, "execute_webhook"),
        (AsyncWebhookAdapter, "get_original_interaction_response"),
        (AsyncWebhookAdapter, "edit_original_interaction_response"),
        (AsyncWebhookAdapter, "delete_original_interaction_response"),
        (AsyncWebhookAdapter, "get_webhook_message"),
        (AsyncWebhookAdapter, "edit_webhook_message"),
        (AsyncWebhookAdapter, "delete_webhook_message"),
        (AsyncWebhookAdapter, "fetch_webhook"),
        (AsyncWebhookAdapter, "fetch_webhook_with_token"),
        (AsyncWebhookAdapter, "edit_webhook"),
        (AsyncWebhookAdapter, "edit_webhook_with_token"),
        (AsyncWebhookAdapter, "delete_webhook"),
        (AsyncWebhookAdapter, "delete_webhook_with_token"),
    )
    missing = [f"{cls.__name__}.{attr}" for cls, attr in required if not callable(getattr(cls, attr, None))]
    if missing:
        raise ImportError("Pycord is missing internals mockcord requires: " + ", ".join(missing))
    problems = []
    for cls, attr in (
        (HTTPClient, "request"),
        (HTTPClient, "static_login"),
        (HTTPClient, "get_from_cdn"),
        (ConnectionState, "parse_ready"),
        (ConnectionState, "parse_message_create"),
        (ConnectionState, "parse_interaction_create"),
        # Intent simulation and member chunking rely on these:
        (ConnectionState, "intents"),
        (ConnectionState, "parse_guild_members_chunk"),
        (discord.Client, "_run_event"),
        (discord.Client, "_schedule_event"),
        # Error classification follows the SDK's own routing and default handlers:
        (_view.ViewStore, "add_view"),
        (_view.BaseView, "on_error"),
        (discord.ui.Modal, "on_error"),
        (_commands.Command, "dispatch_error"),
        (_commands.Cog, "_get_overridden_method"),
        (_commands.Bot, "on_command_error"),
        (BotBase, "on_application_command_error"),
        (ChunkRequest, "done"),
        (DiscordWebSocket, "request_chunks"),
        (discord.Client, "_get_websocket"),
        # Settlement recognizes (and virtualizes) the timers behind these waits:
        (_view.BaseView, "_dispatch_timeout"),
        (_view.BaseView, "_timeout_task_impl"),
        (_ext_tasks.Loop, "_loop"),
        (Typing, "do_typing"),
        (asyncio.timeouts.Timeout, "_on_timeout"),
    ):
        if not hasattr(cls, attr):  # pragma: no cover - fires only if Pycord drops an internal
            problems.append(f"{cls.__name__}.{attr}")
    for name in (
        "create_interaction_response",
        "get_original_interaction_response",
        "edit_original_interaction_response",
        "delete_original_interaction_response",
        "execute_webhook",
        "get_webhook_message",
        "edit_webhook_message",
        "delete_webhook_message",
        "fetch_webhook",
        "fetch_webhook_with_token",
        "edit_webhook",
        "edit_webhook_with_token",
        "delete_webhook",
        "delete_webhook_with_token",
    ):
        helper = getattr(AsyncWebhookAdapter, name, None)
        if not callable(helper) or not callable(getattr(helper, "__get__", None)):
            problems.append(f"AsyncWebhookAdapter.{name}")
    run_event_code = getattr(discord.Client._run_event, "__code__", None)
    if run_event_code is None or "coro" not in run_event_code.co_varnames:  # pragma: no cover
        problems.append("discord.Client._run_event no longer exposes its handler coroutine")
    schedule_code = getattr(discord.Client._schedule_event, "__code__", None)
    if schedule_code is None or not {"_run_event", "_tasks", "create_task"} <= set(
        schedule_code.co_names
    ):  # pragma: no cover
        problems.append("discord.Client._schedule_event scheduling internals changed")
    probe_loop = asyncio.new_event_loop()
    try:
        client_probe = discord.Client(intents=discord.Intents.none(), loop=probe_loop)
        if not hasattr(client_probe, "_listeners"):  # pragma: no cover
            problems.append("discord.Client no longer exposes _listeners")
        if not hasattr(client_probe, "_event_handlers"):  # pragma: no cover
            problems.append("discord.Client no longer exposes _event_handlers")
        if not hasattr(client_probe, "_tasks"):  # pragma: no cover
            problems.append("discord.Client no longer exposes _tasks")
        elif not all(callable(getattr(client_probe._tasks, name, None)) for name in ("add", "discard")):
            problems.append("discord.Client._tasks no longer tracks event tasks")
        if not hasattr(client_probe.http, "_HTTPClient__session"):
            problems.append("HTTPClient.__session")
        store_probe = _view.ViewStore(client_probe._connection)
        for attr in ("_views", "_synced_message_views"):
            if not hasattr(store_probe, attr):  # pragma: no cover
                problems.append(f"ViewStore.{attr}")
        modal_probe = getattr(client_probe._connection, "_modal_store", None)
        if modal_probe is None or not hasattr(modal_probe, "_modals"):  # pragma: no cover
            problems.append("ModalStore._modals")
        bot_probe = discord.Bot(intents=discord.Intents.none(), loop=probe_loop)
        if not isinstance(getattr(bot_probe, "_application_commands", None), dict):
            problems.append("Bot._application_commands")
        if not isinstance(getattr(bot_probe, "_pending_application_commands", None), list):
            problems.append("Bot._pending_application_commands")
    finally:
        probe_loop.close()
    if not hasattr(discord.ui.Button(label="x", custom_id="y"), "_view"):  # pragma: no cover
        problems.append("Item._view")
    impl_probe = getattr(_view.BaseView, "_timeout_task_impl", None)
    if (
        impl_probe is None
        or not inspect.iscoroutinefunction(impl_probe)
        or "self" not in impl_probe.__code__.co_varnames
    ):  # pragma: no cover
        problems.append("BaseView._timeout_task_impl coroutine")
    typing_impl = getattr(Typing, "do_typing", None)
    if (
        not inspect.iscoroutinefunction(typing_impl) or "self" not in typing_impl.__code__.co_varnames
    ):  # pragma: no cover
        problems.append("Typing.do_typing coroutine")
    if not hasattr(asyncio.timeouts.Timeout(0.0), "_task"):  # pragma: no cover
        problems.append("Timeout._task")

    async def _probe_loop_body() -> None:
        pass  # pragma: no cover - the probe body is never run, only introspected

    if not hasattr(_ext_tasks.loop(seconds=1)(_probe_loop_body), "_handle"):  # pragma: no cover
        problems.append("Loop._handle")
    if problems:  # pragma: no cover - only when Pycord changed an internal
        raise ImportError(
            "This Pycord version changed internals mockcord depends on: "
            + ", ".join(problems)
            + ". Please report this at https://github.com/SilentHacks/mockcord/issues."
        )


def verify_loop(loop: asyncio.AbstractEventLoop) -> None:
    """Reject event loops missing capabilities settlement needs."""
    required = ("create_task", "call_soon", "call_later", "call_at", "call_soon_threadsafe", "time")
    missing = [name for name in required if not callable(getattr(loop, name, None))]
    if not hasattr(loop, "_scheduled"):  # pragma: no cover - only on a deficient loop
        missing.append("_scheduled timer heap")
    task = asyncio.current_task()
    for name in ("_exception", "_fut_waiter", "_log_traceback"):
        if task is None or not hasattr(task, name):  # pragma: no cover
            missing.append(f"Task.{name}")
    factory = loop.get_task_factory() if callable(getattr(loop, "get_task_factory", None)) else None
    if factory is not None and not callable(factory):  # pragma: no cover
        missing.append("callable task factory")
    if missing:  # pragma: no cover - only on a deficient loop
        raise SetupError("mockcord requires asyncio loop capabilities: " + ", ".join(missing))
    return None


def is_listener_future(client: discord.Client, waiter: Any) -> bool:
    return any(future is waiter and not future.done() for future in listener_futures(client))


def _listener_wait_for_frame(
    client: discord.Client, task: asyncio.Task[Any], listeners: set[Any] | None = None
) -> bool:  # pragma: no cover
    """True when the task's coroutine stack runs ``asyncio.wait_for`` on a listener."""
    wait_for_code = getattr(asyncio.wait_for, "__code__", None)
    if wait_for_code is None:
        return False
    coroutine: Any = task.get_coro()
    seen: set[int] = set()
    while coroutine is not None and id(coroutine) not in seen:
        seen.add(id(coroutine))
        frame = getattr(coroutine, "cr_frame", None)
        if frame is not None and frame.f_code is wait_for_code:
            future = frame.f_locals.get("fut")
            if (
                is_listener_future(client, future)
                if listeners is None
                else future in listeners and not future.done()
            ):
                return True
        coroutine = getattr(coroutine, "cr_await", None)
    return False


def is_wait_for_listener(
    client: discord.Client, task: asyncio.Task[Any], listeners: set[Any] | None = None
) -> bool:  # pragma: no cover
    """Recognize the CPython 3.11 ``wait_for`` wrapper around a listener future."""
    if sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 11):
        return False
    return _listener_wait_for_frame(client, task, listeners)


def _stored_view_facts(client: discord.Client) -> tuple[set[Any], set[Any]]:
    store = getattr(get_state(client), "_view_store", None)
    futures: set[Any] = set()
    tasks: set[Any] = set()
    if store is None:
        return futures, tasks
    views = {}
    for view, _item in getattr(store, "_views", {}).values():
        views[id(view)] = view
    modal_store = getattr(get_state(client), "_modal_store", None)
    if modal_store is not None:
        views.update((id(modal), modal) for modal in getattr(modal_store, "_modals", {}).values())
    for view in views.values():
        stopped = getattr(view, "_stopped", None)
        if isinstance(stopped, asyncio.Future):
            futures.add(stopped)
            if stopped.done():
                continue
        timeout_task = getattr(view, "_timeout_task", None)
        if timeout_task is not None:
            tasks.add(timeout_task)
    return futures, tasks


def _stored_wait_futures(client: discord.Client) -> set[Any]:
    return _stored_view_facts(client)[0]


def is_view_wait_future(client: discord.Client, waiter: Any) -> bool:
    return waiter in _stored_wait_futures(client) and not waiter.done()


_WAKEUP_CALLBACK_NAMES = frozenset(
    {
        "_set_result_unless_cancelled",  # asyncio.sleep
        "_release_waiter",  # asyncio.wait_for (Python 3.11)
        "_wrapped_set_result",  # discord.ext.tasks SleepHandle
        "_on_timeout",  # asyncio.timeouts.Timeout
    }
)


def is_wakeup_shaped(callback: Any) -> bool:
    """True when a callback has the shape of a timer that resumes a future/task."""
    if getattr(callback, "__name__", "") in _WAKEUP_CALLBACK_NAMES:
        return True
    return isinstance(getattr(callback, "__self__", None), asyncio.Future)


def is_wakeup_callback(callback: Any, args: tuple[Any, ...], waiter: Any, task: asyncio.Task[Any]) -> bool:
    """True when a timer callback exists only to resume this task's current wait."""
    if waiter is not None and (
        any(arg is waiter for arg in args) or getattr(callback, "__self__", None) is waiter
    ):
        return True
    owner = getattr(callback, "__self__", None)
    return (
        getattr(callback, "__name__", "") == "_on_timeout"
        and getattr(type(owner), "__module__", "") == "asyncio.timeouts"
        and getattr(owner, "_task", None) is task
    )


def _view_timeout_task_identity(
    client: discord.Client, task: asyncio.Task[Any], expiry_tasks: set[Any] | None = None
) -> bool:
    """True when task is a registered View/Modal's expiry task."""
    coro = task.get_coro()
    impl = getattr(_view.BaseView, "_timeout_task_impl", None)
    if impl is not None and getattr(coro, "cr_code", None) is getattr(impl, "__code__", None):
        owner = getattr(getattr(coro, "cr_frame", None), "f_locals", {}).get("self")
        if isinstance(owner, _view.BaseView):
            return not owner.is_finished()
    return task in (_stored_view_facts(client)[1] if expiry_tasks is None else expiry_tasks)


def view_expiry_task(
    client: discord.Client, task: asyncio.Task[Any], waiter: Any, expiry_tasks: set[Any] | None = None
) -> bool:
    """True while task is a store-registered View/Modal expiry task suspended on its timer."""
    if waiter is None or waiter.done():
        return False
    return _view_timeout_task_identity(client, task, expiry_tasks)


def _tasks_loop_self(task: asyncio.Task[Any]) -> Any:
    coro = task.get_coro()
    frame = getattr(coro, "cr_frame", None)
    return frame.f_locals.get("self") if frame is not None else None


def is_tasks_loop_task(task: asyncio.Task[Any]) -> bool:
    """True when task runs a discord.ext.tasks Loop's ``_loop`` coroutine."""
    return isinstance(_tasks_loop_self(task), _ext_tasks.Loop)


def tasks_loop_sleep(task: asyncio.Task[Any], waiter: Any) -> bool:
    """True while a discord.ext.tasks Loop is suspended on its between-iteration sleep."""
    if waiter is None or waiter.done():
        return False
    self_obj = _tasks_loop_self(task)
    if not isinstance(self_obj, _ext_tasks.Loop):
        return False
    handle = getattr(self_obj, "_handle", None)
    return getattr(handle, "future", None) is waiter


def typing_interval(task: asyncio.Task[Any], waiter: Any) -> bool:
    """Recognize only the SDK task's direct sleep, including timer construction."""
    if not isinstance(waiter, asyncio.Future) or waiter.done():
        return False
    coro = task.get_coro()
    if getattr(coro, "cr_code", None) is not Typing.do_typing.__code__:
        return False
    frame = getattr(coro, "cr_frame", None)
    owner = frame.f_locals.get("self") if frame is not None else None
    if not isinstance(owner, Typing) or getattr(owner, "task", None) is not task:
        return False
    sleep = getattr(coro, "cr_await", None)
    sleep_frame = getattr(sleep, "cr_frame", None)
    if getattr(sleep, "cr_code", None) is asyncio.sleep.__code__:
        return sleep_frame is not None and sleep_frame.f_locals.get("future") is waiter
    # During call_later the coroutine is executing, not yet suspended.
    # Inspect the exact direct caller, never an HTTP retry's nested sleep.
    if task is not asyncio.current_task():
        return False
    current = inspect.currentframe()
    try:
        while current is not None:
            if current.f_code is asyncio.sleep.__code__:
                return current.f_locals.get("future") is waiter and current.f_back is frame
            current = current.f_back
        return False
    finally:
        del current


def is_intentional_wait_wakeup(
    client: discord.Client, callback: Any, args: tuple[Any, ...], task: asyncio.Task[Any]
) -> bool:
    """True when a timer scheduled right now exists only to resume a wait on this task.

    Covers the shapes identifiable at schedule time, before the task suspends:
    a registered View/Modal expiry task's sleep, a native typing interval,
    an ext.tasks ``SleepHandle``, and a 3.11 listener's ``_release_waiter``.
    Timer wake-ups not identifiable here are still caught at settle time and
    gated at fire time by the env.
    """
    name = getattr(callback, "__name__", "")
    if name == "_set_result_unless_cancelled":
        return _view_timeout_task_identity(client, task) or (bool(args) and typing_interval(task, args[0]))
    if name == "_wrapped_set_result":
        return is_tasks_loop_task(task)
    return name == "_release_waiter" and any(is_listener_future(client, arg) for arg in args)


def _original_callback(callback: Any) -> Any:
    while True:
        original = getattr(callback, "__mockcord_original_callback__", callback)
        if original is callback:
            return callback
        callback = original


def composed_tasks(task: asyncio.Task[Any], waiter: Any) -> list[Any]:
    """Return every unresolved dependency of a supported asyncio composition."""
    found: list[Any] = []
    if isinstance(waiter, asyncio.Task):
        found.append(waiter)
    if type(waiter).__module__ == "asyncio.tasks" and type(waiter).__name__ == "_GatheringFuture":
        found.extend(child for child in getattr(waiter, "_children", ()) if isinstance(child, asyncio.Future))

    for entry in getattr(waiter, "_callbacks", ()) or ():
        callback = entry[0] if isinstance(entry, tuple) else entry
        if getattr(callback, "__module__", "") == "asyncio.tasks" and getattr(
            callback, "__qualname__", ""
        ).endswith("shield.<locals>._outer_done_callback"):
            for name, cell in zip(callback.__code__.co_freevars, callback.__closure__ or (), strict=True):
                value = cell.cell_contents
                if name == "inner" and isinstance(value, asyncio.Future):
                    found.append(value)

    wait_codes = {
        getattr(asyncio.wait, "__code__", None),
        getattr(getattr(getattr(asyncio, "tasks", None), "_wait", None), "__code__", None),
    }
    group_codes = {
        getattr(asyncio.TaskGroup.__aexit__, "__code__", None),
        getattr(getattr(asyncio.TaskGroup, "_aexit", None), "__code__", None),
    }
    coroutine: Any = task.get_coro()
    seen: set[int] = set()
    while coroutine is not None and id(coroutine) not in seen:
        seen.add(id(coroutine))
        frame = getattr(coroutine, "cr_frame", None)
        code = frame.f_code if frame is not None else None
        if frame is not None and code in wait_codes:
            found.extend(child for child in frame.f_locals.get("fs", ()) if isinstance(child, asyncio.Future))
        elif frame is not None and code in group_codes:
            group = frame.f_locals.get("self")
            found.extend(child for child in getattr(group, "_tasks", ()) if isinstance(child, asyncio.Task))
        coroutine = getattr(coroutine, "cr_await", None)
    return list(dict.fromkeys(found))


def task_label(coro: Any) -> str:
    """Name a task, including Pycord's wrapped event callback when present."""
    wrapper = getattr(coro, "__qualname__", "?")
    frame = getattr(coro, "cr_frame", None)
    callback = frame.f_locals.get("coro") if frame is not None else None
    if wrapper.endswith("Client._run_event") and callable(callback):
        return f"{getattr(callback, '__qualname__', '?')} via {wrapper}"
    return wrapper


_REAL_MONOTONIC = _time.monotonic
_clock_owners: set[Any] = set()
_clock_lock = threading.RLock()
_clock_originals: tuple[Any, Any, Any] | None = None


def real_monotonic() -> float:
    return _REAL_MONOTONIC()


class _DatetimeMeta(type):
    def __instancecheck__(cls, instance: Any) -> bool:
        return isinstance(instance, _datetime.datetime)

    def __call__(cls, *args: Any, **kwargs: Any) -> _datetime.datetime:
        return _datetime.datetime(*args, **kwargs)

    def __getattr__(cls, name: str) -> Any:
        return getattr(_datetime.datetime, name)


class _ClockDatetime(metaclass=_DatetimeMeta):
    @classmethod
    def now(cls, tz: Any = None) -> Any:
        from ._runtime import _selected_env

        env = _selected_env()
        if env is None:
            return _datetime.datetime.now(tz)
        current = env.now()
        return current.astimezone(tz) if tz is not None else current.astimezone().replace(tzinfo=None)

    @classmethod
    def utcnow(cls) -> Any:
        from ._runtime import _selected_env

        env = _selected_env()
        return env.now().replace(tzinfo=None) if env is not None else _datetime.datetime.utcnow()


class _DatetimeModule(ModuleType):
    datetime = _ClockDatetime

    def __getattr__(self, name: str) -> Any:
        return getattr(_datetime, name)


def _clock_monotonic() -> float:
    from ._runtime import _selected_env

    env = _selected_env(driver=False)
    return env._virtual_time if env is not None else _REAL_MONOTONIC()


def acquire_clocks(env: Any) -> None:
    """Install process dispatch once, retaining independent loop ownership."""
    global _clock_originals
    with _clock_lock:
        if not _clock_owners:
            utils: Any = discord.utils
            tasks: Any = _ext_tasks
            if utils.datetime is not _datetime or tasks.datetime is not _datetime:
                raise SetupError("Pycord datetime module bindings changed")
            _clock_originals = (_time.monotonic, utils.datetime, tasks.datetime)
            _time.monotonic = _clock_monotonic
            utils.datetime = _DatetimeModule("datetime")
            tasks.datetime = _DatetimeModule("datetime")
        _clock_owners.add(env)


def release_clocks(env: Any) -> None:
    global _clock_originals
    with _clock_lock:
        _clock_owners.discard(env)
        if not _clock_owners and _clock_originals is not None:
            utils: Any = discord.utils
            tasks: Any = _ext_tasks
            _time.monotonic, utils.datetime, tasks.datetime = _clock_originals
            _clock_originals = None


def get_state(client: discord.Client) -> Any:
    """The client's ConnectionState (cache + gateway event parsers)."""
    return client._connection


def message_belongs_to_states(message: discord.Message, states: Collection[Any]) -> bool:
    """Check originating connections, including prior generations, without trusting IDs."""
    state = message._state
    if isinstance(state, (_InteractionMessageState, _WebhookState)):
        state = state._parent
    return state in states


def resource_belongs_to_states(resource: Any, states: Collection[Any]) -> bool:
    """Check native SDK connection provenance before IDs enter public operations."""
    return resource._state in states


def resolve_pending_chunk(state: Any, guild_id: int, nonce: str | None) -> None:
    """Wake a member-chunk request whose guild vanished before it was answered.

    When a guild is created and then immediately left/deleted, Pycord's
    startup chunking (``_chunk_and_dispatch``) parks on a ``ChunkRequest`` that
    its own ``parse_guild_members_chunk`` then drops — the guild is already gone
    from cache, so the chunk we deliver is discarded and the waiter is never
    resolved, leaving the wrapper to burn its full ``wait_for`` timeout. Resolve
    the request directly so it completes at once. A no-op once Pycord has
    already resolved and removed the request (the normal, guild-still-present
    path), so it is safe to call after every chunk delivery.
    """
    requests = getattr(state, "_chunk_requests", None)
    if not requests:
        return
    request = requests.get(guild_id)
    if request is not None and (nonce is None or request.nonce == nonce):
        request.done()
        requests.pop(guild_id, None)


def initialize_http_session(http: HTTPClient) -> None:
    """Provide the session captured by SDK interactions and state-backed webhooks."""
    http._HTTPClient__session = None  # type: ignore[assignment]


def bind_webhook_helper(adapter: Any, name: str) -> Any:
    """Run the real SDK helper against the fake adapter's request implementation."""
    helper = getattr(AsyncWebhookAdapter, name)
    return helper.__get__(adapter, type(adapter))


def install_http(client: discord.Client, http: HTTPClient) -> None:
    """Point every captured HTTP reference at the fake transport."""
    client.http = http  # type: ignore[misc]
    get_state(client).http = http
    tree = getattr(client, "tree", None)
    if tree is not None:
        # CommandTree captures its own HTTP reference at construction time.
        tree._http = http


def install_pycord_event_scheduler(client: discord.Client, loop: asyncio.AbstractEventLoop) -> Any:
    """Allow synchronous simulator setup to queue Pycord event callbacks."""
    original = client._schedule_event

    def schedule(coro: Any, event_name: str, *args: Any, **kwargs: Any) -> Any:
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            wrapped = client._run_event(coro, event_name, *args, **kwargs)
            task = loop.create_task(wrapped, name=f"pycord: {event_name}")
            client._tasks.add(task)
            task.add_done_callback(client._tasks.discard)
            return task
        return original(coro, event_name, *args, **kwargs)

    client._schedule_event = schedule
    return original


def restore_pycord_event_scheduler(client: discord.Client, original: Any) -> None:
    """Restore the event scheduler captured when the environment attached."""
    client._schedule_event = original


@contextmanager
def interaction_command_override(client: discord.Client, command_id: int | None, command: Any):
    """Temporarily bind a resolved command id in Pycord's interaction cache."""
    cache = getattr(client, "_application_commands", None)
    if not isinstance(cache, dict) or command_id is None or command is None:
        yield
        return
    had_saved = command_id in cache
    saved = cache.get(command_id)
    cache[command_id] = command
    try:
        yield
    finally:
        if had_saved:
            cache[command_id] = saved
        else:
            cache.pop(command_id, None)


def install_websocket(client: discord.Client, ws: Any) -> None:
    """Install the fake upstream gateway as ``client.ws``.

    ``Client._get_websocket`` (which ConnectionState uses for chunk requests)
    returns ``self.ws``, so this one assignment routes REQUEST_GUILD_MEMBERS
    — startup chunking, ``Guild.chunk()``, ``Guild.query_members()`` — to the
    fake, instead of crashing on the ``None`` ws of a never-connected client.
    """
    client.ws = ws


def _shards(client: discord.AutoShardedClient) -> dict[int, Any]:
    return client.__dict__["_AutoShardedClient__shards"]


def install_shards(client: discord.AutoShardedClient, shards: dict[int, Any]) -> None:
    """Populate the shard mapping behind ``AutoShardedClient.shards``."""
    installed = _shards(client)
    installed.clear()
    installed.update(shards)


def clear_shards(client: discord.AutoShardedClient) -> None:
    """Remove fake shard adapters when an environment detaches."""
    _shards(client).clear()


def set_guild_ready_timeout(client: discord.Client, timeout: float) -> None:
    """No guilds arrive before our READY; don't wait for stragglers."""
    get_state(client).guild_ready_timeout = timeout


def set_webhook_adapter(adapter: Any) -> Any:
    """Interaction responses go through this context-local adapter, not HTTPClient.

    Returns the previous adapter so it can be restored with
    :func:`reset_webhook_adapter`. We restore by value rather than with a
    ``ContextVar`` token because a restart sets and clears the adapter across
    different async contexts, and a token can only be reset in its own context.
    """
    previous = async_context.get()
    async_context.set(adapter)
    return previous


def reset_webhook_adapter(previous: Any) -> None:
    async_context.set(previous)
