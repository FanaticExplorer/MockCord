"""The DM select workaround must not alter ordinary Pycord use."""

from contextvars import Context
from subprocess import run
from sys import executable
from types import SimpleNamespace

import discord

from mockcord import _sdk_internals


def test_import_does_not_replace_pycord_select_property() -> None:
    run(
        [
            executable,
            "-c",
            "import discord; original = discord.ui.Select.values; "
            "import mockcord; assert discord.ui.Select.values is original",
        ],
        check=True,
    )


def test_dm_select_compat_is_scoped_and_restores_property() -> None:
    select = discord.ui.UserSelect()
    select._selected_values = ["123"]
    select._interaction = SimpleNamespace(  # type: ignore[assignment]
        guild=None,
        data={
            "resolved": {
                "users": {"123": {"id": "123", "username": "alice", "discriminator": "0", "avatar": None}}
            }
        },
        _state=None,
    )
    original = discord.ui.Select.values
    assert select.values == []
    outer = _sdk_internals.dm_user_select_values_compat()
    try:
        patched = discord.ui.Select.values
        assert patched is not original
        assert [user.id for user in select.values] == [123]
        # A separate context still sees the SDK behavior while dispatch is active.
        assert Context().run(lambda: select.values) == []
        inner = _sdk_internals.dm_user_select_values_compat()
        try:
            assert discord.ui.Select.values is patched
        finally:
            _sdk_internals.reset_dm_user_select_values_compat(inner)
        assert [user.id for user in select.values] == [123]
    finally:
        _sdk_internals.reset_dm_user_select_values_compat(outer)
    assert discord.ui.Select.values is original
    assert select.values == []


def test_dm_select_compat_preserves_a_replacement_from_another_library() -> None:
    original = discord.ui.Select.values
    replacement = property(lambda _: "external")
    token = _sdk_internals.dm_user_select_values_compat()
    try:
        setattr(discord.ui.Select, "values", replacement)  # noqa: B010
    finally:
        _sdk_internals.reset_dm_user_select_values_compat(token)
    try:
        assert discord.ui.Select.values is replacement
    finally:
        setattr(discord.ui.Select, "values", original)  # noqa: B010
