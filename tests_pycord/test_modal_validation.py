import discord
import pytest

import mockcord


async def test_pycord_modal_required_radio_and_checkbox_group_validation():
    bot = discord.Bot(intents=discord.Intents.default())
    submitted = []

    class Form(discord.ui.DesignerModal):
        def __init__(self):
            super().__init__(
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
                            discord.CheckboxGroupOption(label="A", value="a"),
                            discord.CheckboxGroupOption(label="B", value="b"),
                        ],
                    ),
                ),
                title="Required controls",
            )

        async def callback(self, interaction):
            submitted.append((self.children[0].item.value, self.children[1].item.values))
            await interaction.response.send_message("ok")

    @bot.slash_command(description="Open required-control modal")
    async def show(ctx):
        await ctx.send_modal(Form())

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        shown = await alice.slash(channel, "show")
        for values, expected in [
            ({}, "Required modal control 'radio' was not supplied"),
            ({"radio": None}, "Required modal control 'radio' was not supplied"),
            ({"radio": "one"}, "Required modal control 'checks' was not supplied"),
            ({"radio": "one", "checks": []}, "Required modal control 'checks' was not supplied"),
            ({"radio": 1, "checks": ["a"]}, "RadioGroup 'radio' expects a string"),
            ({"radio": "one", "checks": [1]}, "CheckboxGroup 'checks' expects string values"),
            ({"radio": "missing", "checks": ["a"]}, "RadioGroup option 'missing' does not exist"),
            ({"radio": "one", "checks": ["missing"]}, "CheckboxGroup option 'missing' does not exist"),
            (
                {"radio": "one", "checks": ["a", "a"]},
                "cannot contain duplicate values",
            ),
        ]:
            with pytest.raises(mockcord.SetupError, match=expected):
                await alice.submit_modal(shown, values)
        assert submitted == []
        result = await alice.submit_modal(shown, {"radio": "one", "checks": ["a", "b"]})
        assert result.response.content == "ok"
        assert submitted == [("one", ["a", "b"])]
        with pytest.raises(mockcord.SetupError, match="already been submitted"):
            await alice.submit_modal(shown, {"radio": "two", "checks": ["a"]})
        assert submitted == [("one", ["a", "b"])]


async def test_pycord_modal_upload_validation_is_atomic(monkeypatch):
    bot = discord.Bot(intents=discord.Intents.default())
    submitted = []

    class Form(discord.ui.DesignerModal):
        def __init__(self):
            super().__init__(
                discord.ui.Label(label="Upload", item=discord.ui.FileUpload(custom_id="upload")),
                discord.ui.Label(label="Accepted", item=discord.ui.Checkbox(custom_id="accepted")),
                title="Upload",
            )

        async def callback(self, interaction):
            files = self.children[0].item.values
            submitted.append((files[0].filename, await files[0].read(), self.children[1].item.value))
            await interaction.response.send_message("ok")

    @bot.slash_command(name="upload-form", description="Open upload modal")
    async def upload_form(ctx):
        await ctx.send_modal(Form())

    async with mockcord.run(bot) as env:
        guild = env.create_guild()
        channel = guild.create_text_channel("general")
        alice = guild.add_member(env.create_user("alice"))
        await bot.sync_commands()
        shown = await alice.slash(channel, "upload-form")
        before = len(env.backend.interactions)

        def unexpected_upload(*args, **kwargs):
            raise AssertionError("An invalid later field committed a staged upload")

        with monkeypatch.context() as patch:
            patch.setattr(env.backend.cdn, "store_attachment", unexpected_upload)
            with pytest.raises(mockcord.SetupError, match="Required modal control 'upload'"):
                await alice.submit_modal(shown, {"accepted": True})
            with pytest.raises(mockcord.SetupError, match="FileUpload expects"):
                await alice.submit_modal(shown, {"upload": "file", "accepted": True})
            with pytest.raises(mockcord.SetupError, match="FileUpload expects"):
                await alice.submit_modal(shown, {"upload": [("bad", "text")], "accepted": True})
            with pytest.raises(mockcord.SetupError, match="expects between 1 and 1 files"):
                await alice.submit_modal(
                    shown,
                    {"upload": [("one", b"1"), ("two", b"2")], "accepted": True},
                )
            with pytest.raises(mockcord.SetupError, match="Checkbox 'accepted' expects a bool"):
                await alice.submit_modal(shown, {"upload": ("one", b"1"), "accepted": "yes"})
        assert submitted == []
        assert len(env.backend.interactions) == before
        result = await alice.submit_modal(shown, {"upload": ("one", b"1"), "accepted": True})
        assert result.response.content == "ok"
        assert submitted == [("one", b"1", True)]
        with pytest.raises(mockcord.SetupError, match="already been submitted"):
            await alice.submit_modal(shown, {"upload": ("two", b"2"), "accepted": False})
        assert submitted == [("one", b"1", True)]
