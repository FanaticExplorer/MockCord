---
title: "Recipes"
description: "MockCord recipes for prefix and slash commands, permissions, modals, buttons, views, cooldowns, sharding, and waits. Snippets depend on bundled examples or fixtures."
---

# Recipes

These are test-side recipes for a Pycord bot project. The first group is drawn from the bundled example bot and test suite in the MockCord source checkout (`examples/bot.py` and `examples/test_bot.py`); the later group labels patterns that assume a particular bot command or listener. Most snippets are not standalone: they rely on that bundled bot or on the fixtures discussed on the linked pages. The bundled files are for contributors; they are not part of the published package and this site does not provide them as downloads.

For a fully displayed project that runs on its own, use the [complete notes-bot project](guides/example-scenarios.md). It includes its own bot factory, fixture, pytest configuration, tests, and standalone script. Use it when you want to copy a whole project rather than a test-side snippet.

Contributors running the bundled example suite from a MockCord source checkout can use:

```bash
uv run pytest examples
```

Or, with MockCord installed in that environment (pytest and pytest-asyncio are default dependencies):

```bash
python -m pytest examples
```

If you need to create an environment first, see [Create a virtual environment](installation.md#create-a-virtual-environment).

## Find a recipe by task

| I want to test... | Recipe |
| --- | --- |
| A prefix command that replies | [A prefix command replies](#a-prefix-command-replies) |
| A slash command with an option | [A slash command with an option](#a-slash-command-with-an-option) |
| A permission-checked slash command | [A permission-gated slash command](#a-permission-gated-slash-command) |
| A deferred slash response and followup | [A deferred slash response and followup](#a-deferred-slash-response-and-followup) |
| Confirm and cancel buttons | [A confirm/cancel button flow](#a-confirmcancel-button-flow) |
| A modal that collects input | [A modal collects input](#a-modal-collects-input) |
| A role-assignment select | [A role panel select](#a-role-panel-select) |
| A view that survives a bot restart | [A persistent view survives a restart](#a-persistent-view-survives-a-restart) |
| A button that opens an edit modal | [A button opens a modal that edits the source message](#a-button-opens-a-modal-that-edits-the-source-message) |
| A cooldown that blocks, then resets | [A cooldown blocks, then resets](#a-cooldown-blocks-then-resets) |
| A sharded bot routing a guild | [A sharded bot routes a guild to its shard](#a-sharded-bot-routes-a-guild-to-its-shard) |
| A duplicate or double post | [Assert the bot posted exactly one message](#assert-the-bot-posted-exactly-one-message) |
| A command that waits for a view prompt | [Pattern: a command waits for a view prompt](#pattern-a-command-waits-for-a-view-prompt) |
| A view that times out | [Pattern: a view times out](#pattern-a-view-times-out) |
| A context menu on a target | [Pattern: a context menu acts on a target](#pattern-a-context-menu-acts-on-a-target) |
| Autocomplete choices | [Pattern: autocomplete offers choices](#pattern-autocomplete-offers-choices) |
| A member entity select | [Pattern: an entity select picks members](#pattern-an-entity-select-picks-members) |
| A welcome listener on join | [Pattern: a welcome listener fires on join](#pattern-a-welcome-listener-fires-on-join) |

## A prefix command replies

This is the `ping` command in the example bot.

```python
async def test_ping(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    await alice.send(channel, "!ping")

    assert channel.last_message.content == "Pong!"
```

## A slash command with an option

The example bot defines `/greet` with a `name` option.

```python
async def test_slash_command_with_option(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    result = await alice.slash(channel, "greet", name="Alice")

    assert result.response.content == "Hello, Alice!"
```

## A permission-gated slash command

The example `/ban` checks `interaction.permissions.ban_members` and then asks Discord to ban the target.

```python
import discord


async def test_ban_requires_permission(mockcord_env):
    guild = mockcord_env.create_guild()
    channel = guild.create_text_channel("mod")
    mods = guild.create_role("Mods", permissions=discord.Permissions(ban_members=True))
    mod = guild.add_member(mockcord_env.create_user("mod"), roles=[mods])
    rando = guild.add_member(mockcord_env.create_user("rando"))
    target = guild.add_member(mockcord_env.create_user("spammer"))

    denied = await rando.slash(channel, "ban", user=target)
    assert denied.response.content == "You can't do that."
    assert guild.get_ban(target) is None

    allowed = await mod.slash(channel, "ban", user=target, reason="spam")
    assert allowed.ephemeral
    assert allowed.response.content == f"Banned {target.mention}: spam"
    assert guild.get_ban(target) is not None
```

## A deferred slash response and followup

The example `/report` defers and then sends its result. The example test checks that the command is acknowledged and that the response text arrived.

```python
async def test_deferred_slash_followup(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    result = await alice.slash(channel, "report")

    assert result.acknowledged
    assert result.response.content == "Report ready."
```

## A confirm/cancel button flow

The example `/purge` posts a view with Confirm and Cancel buttons.

```python
async def test_purge_confirm_button(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    started = await alice.slash(channel, "purge")
    prompt = started.response.message

    confirmed = await alice.click(prompt, label="Confirm")
    assert confirmed.response.content == "Purged."
```

Clicking by `custom_id` works even when a button label changes. Clicking a disabled or missing button raises `SetupError`.

## A modal collects input

The example `/feedback` opens a modal with `name` and `comment` fields.

```python
async def test_feedback_modal(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    shown = await alice.slash(channel, "feedback")
    submitted = await alice.submit_modal(shown, {"name": "Alice", "comment": "Great bot!"})

    assert submitted.response.content == "Thanks Alice!"
    assert submitted.response.ephemeral
```

## A role panel select

The example `!panel` posts a persistent view with a select menu and an Edit button.

```python
async def test_role_panel_selects_multiple_roles(mockcord_env):
    guild = mockcord_env.create_guild()
    channel = guild.create_text_channel("roles")
    guild.create_role("Gamer")
    guild.create_role("Artist")
    alice = guild.add_member(mockcord_env.create_user("alice"))

    await alice.send(channel, "!panel")
    result = await alice.select(
        channel.last_message,
        ["Gamer", "Artist"],
        custom_id="panel:roles",
    )

    assert result.response.ephemeral
    assert {role.name for role in alice.member.roles} >= {"Gamer", "Artist"}
```

The select callback resolves each role from the guild and calls `interaction.user.add_roles(role)`.

## A persistent view survives a restart

The panel's select and Edit button have fixed `custom_id`s and `timeout=None`. The example bot registers the view with `bot.add_view(...)`.

```python
async def test_role_panel_survives_restart(mockcord_env):
    guild = mockcord_env.create_guild()
    channel = guild.create_text_channel("roles")
    guild.create_role("Gamer")
    alice = guild.add_member(mockcord_env.create_user("alice"))

    await alice.send(channel, "!panel")
    panel = channel.last_message

    await mockcord_env.restart_bot(create_bot())
    await alice.select(panel, ["Gamer"], custom_id="panel:roles")

    assert any(role.name == "Gamer" for role in alice.member.roles)
```

`create_bot` here is the factory from the example module. Restart drains the old bot, attaches the new one, and replays the world so the new bot can re-register its persistent view.

## A button opens a modal that edits the source message

The example panel's Edit button opens a modal. On submit, the callback edits the original message.

```python
async def test_role_panel_edit_modal_updates_source_message(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("roles")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    await alice.send(channel, "!panel")
    panel = channel.last_message

    shown = await alice.click(panel, custom_id="panel:edit")
    submitted = await alice.submit_modal(shown, {"title": "Updated panel"})

    assert submitted.response.message.content == "Updated panel"
```

## A cooldown blocks, then resets

The example `!daily` stores a claim time and uses the virtual monotonic clock.

```python
async def test_daily_cooldown(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    await alice.send(channel, "!daily")
    assert_sent(channel, embed_title="Daily Reward")

    await alice.send(channel, "!daily")
    assert_sent(channel, contains="wait")

    await mockcord_env.advance_time(60 * 60 * 24)
    await alice.send(channel, "!daily")
    assert_sent(channel, embed_title="Daily Reward")
```

This recipe uses `mockcord.assert_sent`. For a plain-assert version, inspect `channel.last_message.embeds`.

## A sharded bot routes a guild to its shard

```python
async def test_sharded_bot_routes_guild_to_selected_shard():
    bot = commands.AutoShardedBot(
        command_prefix="!",
        intents=discord.Intents.default(),
        shard_count=2,
    )

    async with mockcord.run(bot) as env:
        guild = env.create_guild("Shard one", shard_id=1)

        assert (guild.id >> 22) % bot.shard_count == 1
        assert bot.get_shard(1) is not None
```

## Assert the bot posted exactly one message

```python
async def test_no_double_post(mockcord_env):
    channel = mockcord_env.create_guild().create_text_channel("general")
    alice = mockcord_env.guild.add_member(mockcord_env.create_user("alice"))

    await alice.send(channel, "!ping")

    posts = [
        entry
        for entry in mockcord_env.http_requests
        if entry.method == "POST" and "/messages" in entry.path
    ]
    assert len(posts) == 1
```

The HTTP log records every attempted REST call, including the user's send and the bot's reply. Adjust the path filter to the behavior you are counting.

## Pattern: a command waits for a view prompt

This recipe assumes a bot command sends a view and then awaits `view.wait()`:

```python
class Consent(discord.ui.View):
    agreed = False

    @discord.ui.button(label="Agree")
    async def agree(self, button, interaction):
        await interaction.response.defer()
        self.agreed = True
        self.stop()


@bot.slash_command(description="Store your account")
async def consent(ctx):
    view = Consent()
    await ctx.respond("Store your account?", view=view, ephemeral=True)
    await view.wait()
    if view.agreed:
        await store_account(ctx.interaction.user)
```

View and modal completion waits are recognized by settlement, so the command can remain paused while the actor call returns. The test clicks the button, and the command resumes:

```python
opened = await alice.slash(channel, "consent")
await alice.click(opened.response.message, label="Agree")
```

If the command instead awaits a future, event, or queue that MockCord does not recognize, declare that specific wait from the test. Keep the production code independent of MockCord by patching the wait function:

```python
class ConsentScreen:
    async def wait_for_decision(self, decision):
        return await asyncio.shield(decision)


async def test_consent(mockcord_env, monkeypatch):
    original = bot.consent_screen.wait_for_decision
    monkeypatch.setattr(
        bot.consent_screen,
        "wait_for_decision",
        lambda *args, **kwargs: mockcord_env.external_wait(
            original(*args, **kwargs),
            reason="member consent",
        ),
    )
    ...
```

Because `external_wait` must be declared from inside the command's own task, wrap the replacement around that call site only. Leave other waits untouched, and they continue to hit the diagnostic timeout.

## Pattern: a view times out

This recipe assumes a command posts a `View(timeout=60)` whose timeout handler edits the message:

```python
await alice.slash(channel, "offer")
await mockcord_env.advance_time(60)
assert "expired" in channel.last_message.content
```

`advance_time` fires the view timeout and settles the resulting edit. See [Time control](guides/time-control.md).

## Pattern: a context menu acts on a target

Assuming the bot defines a user context-menu command named `Report member`:

```python
result = await alice.context_menu(channel, "Report member", bob)
assert result.ephemeral
assert "reported" in result.response.content.lower()
```

Message context menus take a message target. The target must be visible to the actor and belong to the invocation channel.

## Pattern: autocomplete offers choices

Assuming the bot defines a slash command whose `name` option has autocomplete:

```python
choices = await alice.autocomplete(channel, "tag", "name", "py")
assert [choice["value"] for choice in choices] == ["python", "pytest"]
```

The focused value is the text typed so far. See [Test Pycord slash commands](guides/testing-slash-commands.md#autocomplete).

## Pattern: an entity select picks members

Assuming the bot replies with a view containing a UserSelect with `custom_id="who"`:

```python
result = await alice.slash(channel, "assign")
picked = await alice.select(result.response.message, [alice, bob], custom_id="who")
assert picked.response.content == "Picked alice, bob"
```

Entity selects accept the matching MockCord handles. See [Components and modals](guides/components.md#selecting-values).

## Pattern: a welcome listener fires on join

Assuming the bot listens for member joins and posts a welcome message:

```python
guild = mockcord_env.create_guild()
welcome = guild.create_text_channel("welcome")

newbie = guild.add_member(mockcord_env.create_user("newbie"))
await mockcord_env.settle()

assert newbie.mention in welcome.last_message.content
```

`add_member` dispatches the join event. The extra `settle()` makes the timing explicit for a listener triggered by a builder.

## See also

- [Messages and prefix commands](guides/messages.md)
- [Slash commands and interactions](guides/interactions.md)
- [Components and modals](guides/components.md)
- [Permissions](guides/permissions.md)
- [Time control](guides/time-control.md)
- [Error diagnostics](guides/diagnostics.md)
