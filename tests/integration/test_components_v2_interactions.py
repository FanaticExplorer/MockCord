import discord
import pytest

import mockcord


async def test_v2_nested_button_and_select_include_component_ids():
    bot = discord.Bot(intents=discord.Intents.default())
    seen = {}

    @bot.slash_command(name="panel")
    async def panel(ctx):
        view = discord.ui.DesignerView()
        button = discord.ui.Button(label="Open", custom_id="open", id=11)
        select = discord.ui.Select(
            custom_id="choice", options=[discord.SelectOption(label="Red", value="red")], id=21
        )

        async def on_button(interaction):
            seen["button"] = interaction.data
            await interaction.response.send_message("opened")

        async def on_select(interaction):
            seen["select"] = interaction.data
            await interaction.response.send_message(interaction.data["values"][0])

        button.callback = on_button
        select.callback = on_select
        view.add_item(
            discord.ui.Container(discord.ui.Section(discord.ui.TextDisplay("Choose"), accessory=button))
        )
        view.add_item(discord.ui.Container(discord.ui.ActionRow(select)))
        await ctx.respond(view=view)

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        result = await alice.slash(channel, "panel")
        await alice.click(result.response.message, custom_id="open")
        assert seen["button"]["id"] == 11
        picked = await alice.select(result.response.message, ["red"], custom_id="choice")
        assert picked.response.content == "red"
        assert seen["select"]["id"] == 21


async def test_nested_ambiguous_and_noninteractive_buttons_are_rejected(env, channel, alice):
    view = discord.ui.View()
    view.add_item(discord.ui.Button(label="same", custom_id="a"))
    view.add_item(discord.ui.Button(label="same", custom_id="b"))
    view.add_item(discord.ui.Button(label="link", url="https://example.invalid"))
    view.add_item(discord.ui.Button(label="disabled", custom_id="disabled", disabled=True))
    view.add_item(
        discord.ui.Select(
            custom_id="select",
            options=[
                discord.SelectOption(label="One", value="one"),
                discord.SelectOption(label="Two", value="two"),
            ],
            max_values=2,
        )
    )
    message = await env.bot.get_channel(channel.id).send(view=view)
    with pytest.raises(mockcord.SetupError, match="Ambiguous"):
        await alice.click(message, label="same")
    with pytest.raises(mockcord.SetupError, match="link or premium"):
        await alice.click(message, label="link")
    with pytest.raises(mockcord.SetupError, match="disabled"):
        await alice.click(message, custom_id="disabled")
    with pytest.raises(mockcord.SetupError, match="must be a sequence"):
        await alice.select(message, "one", custom_id="select")
    with pytest.raises(mockcord.SetupError, match="between 1 and 2"):
        await alice.select(message, [], custom_id="select")
    with pytest.raises(mockcord.SetupError, match="duplicate values"):
        await alice.select(message, ["one", "one"], custom_id="select")
    with pytest.raises(mockcord.SetupError, match="expects string values"):
        await alice.select(message, [1], custom_id="select")
    with pytest.raises(mockcord.SetupError, match="option 'missing' does not exist"):
        await alice.select(message, ["missing"], custom_id="select")
    selected = await alice.select(message, ["one"], custom_id="select")
    assert selected.response is None


async def test_modern_modal_values_wrappers_and_component_open_source_message():
    bot = discord.Bot(intents=discord.Intents.default())
    captured = {}

    class Form(discord.ui.DesignerModal):
        def __init__(self):
            super().__init__(
                discord.ui.Label(label="Name", item=discord.ui.InputText(custom_id="name")),
                title="Form",
            )

        async def callback(self, interaction):
            captured["name"] = self.children[0].item.value
            await interaction.response.edit_message(content="submitted", view=None)

    @bot.slash_command(name="form")
    async def form(ctx):
        class OpenView(discord.ui.View):
            @discord.ui.button(label="Open", custom_id="open")
            async def open_form(self, button, interaction):
                await interaction.response.send_modal(Form())

        await ctx.respond("form", view=OpenView())

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        original = (await alice.slash(channel, "form")).response
        opened = await alice.click(original.message, custom_id="open")
        submitted = await alice.submit_modal(opened, {"name": "Alice"})
        assert submitted.response.id == original.id
        assert submitted.response.content == "submitted"
        assert captured["name"] == "Alice"


async def test_user_handle_can_drive_dm_components(env):
    user = env.create_user("dm-user")
    seen = {}

    async def on_message(message: discord.Message) -> None:
        if message.author.bot:
            return
        view = discord.ui.View()
        button = discord.ui.Button(label="DM", custom_id="dm-button")

        async def callback(interaction: discord.Interaction) -> None:
            seen["guild"] = interaction.guild
            await interaction.response.send_message("dm clicked")

        button.callback = callback
        view.add_item(button)
        await message.channel.send("reply", view=view)

    env.bot.add_listener(on_message, "on_message")
    await user.send_dm("hello")
    response = user.dm_channel.last_message
    result = await user.click(response, custom_id="dm-button")
    assert result.response.content == "dm clicked"
    assert seen["guild"] is None


async def test_user_handle_resolves_user_select_in_dm(env):
    user = env.create_user("dm-user")
    target = env.create_user("selected-user")
    seen = {}

    async def on_message(message: discord.Message) -> None:
        if message.author.bot:
            return
        view = discord.ui.View()
        select = discord.ui.UserSelect(custom_id="dm-user-select", min_values=1)

        async def callback(interaction: discord.Interaction) -> None:
            seen["values"] = select.values
            seen["data"] = interaction.data
            await interaction.response.send_message("selected")

        select.callback = callback
        view.add_item(select)
        await message.channel.send("choose a user", view=view)

    env.bot.add_listener(on_message, "on_message")
    await user.send_dm("show picker")
    prompt = user.dm_channel.last_message

    result = await user.select(prompt, [target], custom_id="dm-user-select")

    assert result.response.content == "selected"
    # Pycord's UserSelect.values returns [] for every DM because its resolver
    # exits early when interaction.guild is None. The interaction payload still
    # carries the selection and resolved user needed by SDKs that support DM values.
    assert len(seen["values"]) == 1
    assert seen["values"][0].id == target.id
    assert seen["values"][0].name == target.name
    assert seen["data"]["values"] == [str(target.id)]
    assert seen["data"]["resolved"]["users"][str(target.id)]["username"] == target.name


async def test_modal_text_input_validation_is_reported_through_actor_api(env, channel, alice):
    class Form(discord.ui.DesignerModal):
        def __init__(self):
            super().__init__(
                discord.ui.Label(
                    label="Name", item=discord.ui.InputText(custom_id="name", min_length=2, max_length=4)
                ),
                title="Text",
            )

        async def callback(self, interaction):
            await interaction.response.send_message("ok")

    class Opener:
        pass

    @env.bot.slash_command(name="show")
    async def show(ctx):
        await ctx.send_modal(Form())

    await env.bot.sync_commands()
    opened = await alice.slash(channel, "show")
    for values, expected in [
        ([], "dict keyed by custom_id"),
        ({"other": "x"}, "Unknown modal custom_id 'other'"),
        ({}, "Required modal control 'name' was not supplied"),
        ({"name": 1}, "expects a string"),
        ({"name": "A"}, "shorter than min_length=2"),
        ({"name": "Alice"}, "exceeds max_length=4"),
    ]:
        with pytest.raises(mockcord.SetupError, match=expected):
            await alice.submit_modal(opened, values)
    result = await alice.submit_modal(opened, {"name": "Amy"})
    assert result.response.content == "ok"


async def test_modal_choice_validation_is_reported_through_actor_api(env, channel, alice):
    captured = {}

    class Form(discord.ui.DesignerModal):
        def __init__(self):
            super().__init__(
                discord.ui.Label(
                    label="Color",
                    item=discord.ui.Select(
                        custom_id="color",
                        min_values=1,
                        max_values=2,
                        options=[
                            discord.SelectOption(label=x.title(), value=x) for x in ("red", "blue", "green")
                        ],
                    ),
                ),
                discord.ui.Label(
                    label="Radio",
                    item=discord.ui.RadioGroup(
                        custom_id="radio",
                        options=[
                            discord.RadioGroupOption(label="One", value="one"),
                            discord.RadioGroupOption(label="Two", value="two"),
                        ],
                    ),
                ),
                discord.ui.Label(
                    label="Checks",
                    item=discord.ui.CheckboxGroup(
                        custom_id="checks",
                        options=[
                            discord.CheckboxGroupOption(label="One", value="one"),
                            discord.CheckboxGroupOption(label="Two", value="two"),
                        ],
                        required=False,
                    ),
                ),
                discord.ui.Label(
                    label="Person",
                    item=discord.ui.Select(
                        select_type=discord.ComponentType.user_select,
                        custom_id="person",
                        required=False,
                    ),
                ),
                title="Choices",
            )

        async def callback(self, interaction):
            captured.update(
                color=self.children[0].item.values,
                radio=self.children[1].item.value,
                checks=self.children[2].item.values,
                person=[member.id for member in self.children[3].item.values],
            )
            await interaction.response.send_message("ok")

    @env.bot.slash_command(name="show")
    async def show(ctx):
        await ctx.send_modal(Form())

    await env.bot.sync_commands()
    opened = await alice.slash(channel, "show")
    for values, expected in [
        ({"radio": "one"}, "Required modal control 'color' was not supplied"),
        ({"color": ["red", "red"], "radio": "one"}, "cannot contain duplicate values"),
        ({"color": [1], "radio": "one"}, "expects string values"),
        ({"color": ["red", "blue", "green"], "radio": "one"}, "expects between 1 and 2 values"),
        ({"color": ["missing"], "radio": "one"}, "Select option 'missing' does not exist"),
        ({"color": ["red"]}, "Required modal control 'radio' was not supplied"),
        ({"color": ["red"], "radio": None}, "Required modal control 'radio' was not supplied"),
        ({"color": ["red"], "radio": 1}, r"RadioGroup .* expects a string"),
        ({"color": ["red"], "radio": "missing"}, "RadioGroup option 'missing' does not exist"),
        (
            {"color": ["red"], "radio": "one", "checks": [1]},
            r"CheckboxGroup .* expects string values",
        ),
        (
            {"color": ["red"], "radio": "one", "checks": ["missing"]},
            "CheckboxGroup option 'missing' does not exist",
        ),
        (
            {"color": ["red"], "radio": "one", "checks": ["one", "one"]},
            "cannot contain duplicate values",
        ),
        (
            {"color": ["red"], "radio": "one", "person": ["alice"]},
            "USER_SELECT expects",
        ),
    ]:
        with pytest.raises(mockcord.SetupError, match=expected):
            await alice.submit_modal(opened, values)
    assert captured == {}
    bob = env.guild.add_member(env.create_user("bob"))
    result = await alice.submit_modal(
        opened,
        {"color": ["red"], "radio": "one", "checks": ["one", "two"], "person": [bob]},
    )
    assert result.response.content == "ok"
    assert captured == {
        "color": ["red"],
        "radio": "one",
        "checks": ["one", "two"],
        "person": [bob.id],
    }
    opened = await alice.slash(channel, "show")
    result = await alice.submit_modal(
        opened,
        {"color": ["red"], "radio": "one", "checks": [], "person": []},
    )
    assert result.response.content == "ok"
    assert captured == {"color": ["red"], "radio": "one", "checks": [], "person": []}
    with pytest.raises(mockcord.SetupError, match="did not respond with a modal"):
        await alice.submit_modal(result, {})


async def test_modal_upload_and_checkbox_validation_is_reported_through_actor_api(
    env, channel, alice, monkeypatch
):
    submissions = []

    class Form(discord.ui.DesignerModal):
        def __init__(self):
            super().__init__(
                discord.ui.Label(label="Upload", item=discord.ui.FileUpload(custom_id="upload")),
                discord.ui.Label(
                    label="Accepted",
                    item=discord.ui.Checkbox(custom_id="accepted"),
                ),
                title="Files",
            )

        async def callback(self, interaction):
            values = self.children[0].item.values
            submissions.append((values[0].filename, await values[0].read(), self.children[1].item.value))
            await interaction.response.send_message("ok")

    @env.bot.slash_command(name="show")
    async def show(ctx):
        await ctx.send_modal(Form())

    await env.bot.sync_commands()
    opened = await alice.slash(channel, "show")
    before = len(env.backend.interactions)

    def unexpected_upload(*args, **kwargs):
        raise AssertionError("An invalid later field committed a staged upload")

    with monkeypatch.context() as patch:
        patch.setattr(env.backend.cdn, "store_attachment", unexpected_upload)
        with pytest.raises(mockcord.SetupError, match="Required modal control 'upload'"):
            await alice.submit_modal(opened, {"accepted": True})
        with pytest.raises(mockcord.SetupError, match="FileUpload expects"):
            await alice.submit_modal(opened, {"upload": "file", "accepted": True})
        with pytest.raises(mockcord.SetupError, match="FileUpload expects"):
            await alice.submit_modal(opened, {"upload": [("bad", "text")], "accepted": True})
        with pytest.raises(mockcord.SetupError, match="expects between 1 and 1 files"):
            await alice.submit_modal(
                opened,
                {"upload": [("one", b"1"), ("two", b"2")], "accepted": True},
            )
        with pytest.raises(mockcord.SetupError, match="Checkbox 'accepted' expects a bool"):
            await alice.submit_modal(opened, {"upload": ("one", b"1"), "accepted": "yes"})
    assert submissions == []
    assert len(env.backend.interactions) == before
    result = await alice.submit_modal(opened, {"upload": ("one", b"1"), "accepted": True})
    assert result.response.content == "ok"
    assert submissions == [("one", b"1", True)]
    with pytest.raises(mockcord.SetupError, match="already been submitted"):
        await alice.submit_modal(opened, {"upload": ("two", b"2"), "accepted": False})
    assert submissions == [("one", b"1", True)]


async def test_ephemeral_v2_edits_preserve_visibility_for_update_and_original_response():
    bot = discord.Bot(intents=discord.Intents.default())

    @bot.slash_command(name="update-panel")
    async def update_panel(ctx):
        view = discord.ui.DesignerView()
        button = discord.ui.Button(label="Update", custom_id="private-update")

        async def update_message(interaction):
            await interaction.response.edit_message(
                view=discord.ui.DesignerView(
                    discord.ui.Container(discord.ui.TextDisplay("Updated private panel"))
                )
            )

        button.callback = update_message
        view.add_item(
            discord.ui.Container(
                discord.ui.Section(discord.ui.TextDisplay("Private panel"), accessory=button)
            )
        )
        await ctx.respond(view=view, ephemeral=True)

    @bot.slash_command(name="original-panel")
    async def original_panel(ctx):
        view = discord.ui.DesignerView(discord.ui.Container(discord.ui.TextDisplay("Private panel")))
        await ctx.respond(view=view, ephemeral=True)
        await ctx.interaction.edit_original_response(
            view=discord.ui.DesignerView(
                discord.ui.Container(discord.ui.TextDisplay("Updated private panel"))
            )
        )

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        bob = guild.add_member(env.create_user("bob"))
        await bot.sync_commands()
        result = await alice.slash(channel, "update-panel")
        assert result.response.ephemeral
        await alice.click(result.response.message, custom_id="private-update")
        edited = env.backend.get_message(channel.id, result.response.id)
        assert edited.is_ephemeral and edited.visible_to(alice.id) and not edited.visible_to(bob.id)
        result = await alice.slash(channel, "original-panel")
        edited = env.backend.get_message(channel.id, result.response.id)
        assert edited.is_ephemeral and edited.visible_to(alice.id) and not edited.visible_to(bob.id)


async def test_optional_modal_upload_and_checkbox_group_clear_to_empty(env, channel, alice):
    captured = {}

    class Form(discord.ui.DesignerModal):
        def __init__(self):
            super().__init__(
                discord.ui.Label(
                    label="Upload",
                    item=discord.ui.FileUpload(
                        custom_id="upload", required=False, min_values=2, max_values=3
                    ),
                ),
                discord.ui.Label(
                    label="Checks",
                    item=discord.ui.CheckboxGroup(
                        custom_id="checks",
                        options=[
                            discord.CheckboxGroupOption(label="One", value="one"),
                            discord.CheckboxGroupOption(label="Two", value="two"),
                        ],
                        required=False,
                        min_values=2,
                        max_values=2,
                    ),
                ),
                title="Optional choices",
            )

        async def callback(self, interaction):
            captured.update(upload=self.children[0].item.values, checks=self.children[1].item.values)
            await interaction.response.send_message("ok")

    @env.bot.slash_command(name="show")
    async def show(ctx):
        await ctx.send_modal(Form())

    await env.bot.sync_commands()
    opened = await alice.slash(channel, "show")
    with pytest.raises(mockcord.SetupError, match="expects between 2 and 3 files"):
        await alice.submit_modal(opened, {"upload": [("one", b"1")], "checks": []})
    with pytest.raises(mockcord.SetupError, match="expects between 2 and 2 values"):
        await alice.submit_modal(opened, {"upload": [], "checks": ["one"]})
    assert captured == {}
    result = await alice.submit_modal(opened, {"upload": [], "checks": []})
    assert result.response.content == "ok"
    assert captured == {"upload": [], "checks": []}


async def test_modal_optional_omissions_preserve_explicit_checkbox_choice(env, channel, alice):
    submitted = []

    class Form(discord.ui.DesignerModal):
        def __init__(self):
            super().__init__(
                discord.ui.Label(
                    label="Optional radio",
                    item=discord.ui.RadioGroup(
                        custom_id="radio",
                        options=[
                            discord.RadioGroupOption(label="One", value="one"),
                            discord.RadioGroupOption(label="Two", value="two"),
                        ],
                        required=False,
                    ),
                ),
                discord.ui.Label(
                    label="Preselected checkbox",
                    item=discord.ui.Checkbox(custom_id="accepted", default=True),
                ),
                discord.ui.Label(
                    label="Required choices",
                    item=discord.ui.CheckboxGroup(
                        custom_id="checks",
                        options=[discord.CheckboxGroupOption(label="One", value="one")],
                        required=True,
                        min_values=1,
                    ),
                ),
                title="Optional inputs",
            )

        async def callback(self, interaction):
            submitted.append(
                (self.children[0].item.value, self.children[1].item.value, self.children[2].item.values)
            )
            await interaction.response.send_message("saved")

    @env.bot.slash_command(name="show")
    async def show(ctx):
        await ctx.send_modal(Form())

    await env.bot.sync_commands()
    shown = await alice.slash(channel, "show")
    with pytest.raises(mockcord.SetupError):
        await alice.submit_modal(shown, {})
    assert submitted == []
    result = await alice.submit_modal(shown, {"checks": ["one"]})
    assert result.response.content == "saved"
    assert submitted == [(None, True, ["one"])]
