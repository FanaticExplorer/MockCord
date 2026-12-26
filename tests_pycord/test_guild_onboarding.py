import discord
import pytest
from discord.http import Route

import mockcord

ONBOARDING_ROUTE = "/guilds/{guild_id}/onboarding"


async def _get_onboarding(bot, guild_id):
    return await bot.http.get_onboarding(guild_id)


async def _put_onboarding(bot, guild_id, payload, *, reason=None):
    return await bot.http.request(
        Route("PUT", ONBOARDING_ROUTE, guild_id=guild_id), json=payload, reason=reason
    )


def _community_guild(env, name="Onboarding Guild", channel_count=7):
    guild = env.create_guild(name, features=["COMMUNITY"])
    channels = [guild.create_text_channel(f"default-{index}") for index in range(channel_count)]
    return guild, channels


def _raw_prompt(guild, *, prompt_id="101", option_id="201", channel=None, role=None):
    channel = channel or next(iter(guild.channels.values())).id
    option = {
        "id": option_id,
        "title": "Pick me",
        "description": "A prompt option",
        "channel_ids": [str(channel)],
        "role_ids": [str(role)] if role is not None else [],
    }
    return {
        "id": prompt_id,
        "type": 0,
        "title": "Choose",
        "options": [option],
        "single_select": False,
        "required": True,
        "in_onboarding": True,
    }


def _save_permissions(env, guild_id):
    return {role.id: role.permissions for role in env.backend.get_guild(guild_id).roles.values()}


def _restore_permissions(env, guild_id, permissions):
    for role in env.backend.get_guild(guild_id).roles.values():
        role.permissions = permissions[role.id]


def _deny_permissions(env, guild_id, *names):
    mask = ~discord.Permissions(**{name: True for name in names}).value
    for role in env.backend.get_guild(guild_id).roles.values():
        role.permissions &= mask


async def test_pycord_onboarding_lifecycle_and_sdk_roundtrip():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild, channels = _community_guild(env)
        role = guild.create_role("Members", permissions=discord.Permissions(view_channel=True))
        emoji = guild.create_emoji("sparkle")
        await env.settle()
        cached = bot.get_guild(guild.id)

        onboarding = await cached.onboarding()
        assert isinstance(onboarding, discord.Onboarding)
        assert onboarding.guild is cached
        assert onboarding.prompts == []
        assert onboarding.default_channel_ids == []
        assert onboarding.enabled is False
        assert onboarding.mode is discord.OnboardingMode.default
        assert await _get_onboarding(bot, guild.id) == {
            "guild_id": str(guild.id),
            "prompts": [],
            "default_channel_ids": [],
            "enabled": False,
            "mode": 0,
        }

        cached_role = cached.get_role(role.id)
        cached_emoji = cached.get_emoji(emoji.id)
        cached_channels = [cached.get_channel(channel.id) for channel in channels]
        custom_option = discord.PromptOption(
            title="Custom emoji",
            description="Uses a guild emoji",
            channels=[cached_channels[0]],
            roles=[cached_role],
            emoji=cached_emoji,
        )
        unicode_option = discord.PromptOption(
            title="Unicode emoji",
            description=None,
            channels=[cached_channels[1]],
            emoji=discord.PartialEmoji(name="🔥"),
        )
        prompt = discord.OnboardingPrompt(
            type=discord.PromptType.multiple_choice,
            title="What do you want to do?",
            options=[custom_option, unicode_option],
            single_select=False,
            required=True,
            in_onboarding=True,
        )
        edited = await cached.edit_onboarding(
            prompts=[prompt],
            default_channels=cached_channels,
            enabled=True,
            mode=discord.OnboardingMode.default,
            reason="initial onboarding",
        )
        await env.settle()
        assert isinstance(edited, discord.Onboarding)
        assert edited.enabled is True
        assert edited.mode is discord.OnboardingMode.default
        assert edited.default_channel_ids == [channel.id for channel in channels]
        assert len(edited.prompts) == 1
        returned_prompt = edited.prompts[0]
        assert returned_prompt.id == prompt.id
        assert returned_prompt.type is discord.PromptType.multiple_choice
        assert returned_prompt.title == "What do you want to do?"
        assert returned_prompt.single_select is False
        assert returned_prompt.required is True
        assert returned_prompt.in_onboarding is True
        assert [option.id for option in returned_prompt.options] == [
            custom_option.id,
            unicode_option.id,
        ]
        returned_custom = returned_prompt.options[0]
        assert returned_custom.title == "Custom emoji"
        assert returned_custom.description == "Uses a guild emoji"
        assert [channel.id for channel in returned_custom.channels] == [channels[0].id]
        assert [role.id for role in returned_custom.roles] == [role.id]
        assert isinstance(returned_custom.emoji, discord.Emoji)
        assert returned_custom.emoji.id == emoji.id
        returned_unicode = returned_prompt.options[1]
        assert returned_unicode.title == "Unicode emoji"
        assert returned_unicode.description is None
        assert [channel.id for channel in returned_unicode.channels] == [channels[1].id]
        assert returned_unicode.roles == []
        assert isinstance(returned_unicode.emoji, discord.PartialEmoji)
        assert returned_unicode.emoji.id is None
        assert returned_unicode.emoji.name == "🔥"

        raw = await _get_onboarding(bot, guild.id)
        assert raw["guild_id"] == str(guild.id)
        assert raw["enabled"] is True
        assert raw["mode"] == 0
        assert raw["default_channel_ids"] == [str(channel.id) for channel in channels]
        assert len(raw["prompts"]) == 1
        raw_prompt = raw["prompts"][0]
        assert raw_prompt["id"] == str(prompt.id)
        assert raw_prompt["type"] == 0
        assert raw_prompt["title"] == "What do you want to do?"
        assert raw_prompt["single_select"] is False
        assert raw_prompt["required"] is True
        assert raw_prompt["in_onboarding"] is True
        assert raw_prompt["options"] == [
            {
                "id": str(custom_option.id),
                "channel_ids": [str(channels[0].id)],
                "role_ids": [str(role.id)],
                "title": "Custom emoji",
                "description": "Uses a guild emoji",
                "emoji": {"id": str(emoji.id), "name": "sparkle", "animated": False},
                "emoji_id": str(emoji.id),
                "emoji_name": "sparkle",
                "emoji_animated": False,
            },
            {
                "id": str(unicode_option.id),
                "channel_ids": [str(channels[1].id)],
                "role_ids": [],
                "title": "Unicode emoji",
                "description": None,
                "emoji": {"id": None, "name": "🔥", "animated": False},
                "emoji_name": "🔥",
                "emoji_animated": False,
            },
        ]
        assert await _get_onboarding(bot, guild.id) == raw

        updated = await edited.edit(
            mode=discord.OnboardingMode.advanced,
            reason="switch mode",
        )
        await env.settle()
        assert updated.mode is discord.OnboardingMode.advanced
        assert [item.id for item in updated.prompts] == [prompt.id]
        assert [option.id for option in updated.prompts[0].options] == [
            custom_option.id,
            unicode_option.id,
        ]
        assert updated.default_channel_ids == [channel.id for channel in channels]
        assert updated.enabled is True

        added = await updated.add_prompt(
            discord.PromptType.dropdown,
            "Added prompt",
            [discord.PromptOption(title="Role only", roles=[cached_role])],
            True,
            False,
            False,
            reason="add prompt",
        )
        await env.settle()
        assert len(added.prompts) == 2
        added_prompt = added.get_prompt(added.prompts[1].id)
        assert added_prompt is not None
        assert added_prompt.type is discord.PromptType.dropdown
        assert added_prompt.title == "Added prompt"
        assert added_prompt.id not in {prompt.id, custom_option.id, unicode_option.id}
        assert added.get_prompt(prompt.id) is not None
        raw_two = await _get_onboarding(bot, guild.id)
        assert [item["id"] for item in raw_two["prompts"]] == [
            str(prompt.id),
            str(added_prompt.id),
        ]

        removed = await added.delete_prompt(added_prompt.id, reason="remove prompt")
        await env.settle()
        assert len(removed.prompts) == 1
        assert removed.get_prompt(prompt.id) is not None
        assert removed.get_prompt(added_prompt.id) is None
        raw_removed = await _get_onboarding(bot, guild.id)
        assert [item["id"] for item in raw_removed["prompts"]] == [str(prompt.id)]

        disabled = await removed.edit(enabled=False)
        await env.settle()
        assert disabled.enabled is False
        assert (await _get_onboarding(bot, guild.id))["enabled"] is False


async def test_pycord_onboarding_ids_and_option_shapes():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild, channels = _community_guild(env, channel_count=2)
        role = guild.create_role("Role")
        emoji = guild.create_emoji("custom")
        await env.settle()
        await _put_onboarding(
            bot,
            guild.id,
            {"prompts": [_raw_prompt(guild, option_id="9007199254740992", role=role.id)]},
        )
        raw = await _get_onboarding(bot, guild.id)
        assert raw["prompts"][0]["id"] == "101"
        assert raw["prompts"][0]["options"][0]["id"] == "9007199254740992"

        await _put_onboarding(
            bot,
            guild.id,
            {
                "prompts": [
                    {
                        "id": 0,
                        "type": 1,
                        "title": "Generated option id",
                        "options": [
                            {
                                "title": "Channel option",
                                "channel_ids": [str(channels[0].id)],
                                "description": "",
                                "emoji_id": str(emoji.id),
                                "emoji_name": "custom",
                                "emoji_animated": False,
                            }
                        ],
                        "single_select": True,
                        "required": False,
                        "in_onboarding": False,
                    }
                ]
            },
        )
        raw = await _get_onboarding(bot, guild.id)
        prompt = raw["prompts"][0]
        assert prompt["id"] == "0"
        assert prompt["type"] == 1
        assert prompt["single_select"] is True
        assert prompt["required"] is False
        assert prompt["in_onboarding"] is False
        generated_id = prompt["options"][0]["id"]
        assert generated_id.isdigit() and int(generated_id) > 0
        assert generated_id != "9007199254740992"
        assert prompt["options"][0]["description"] == ""
        assert prompt["options"][0]["emoji"] == {
            "id": str(emoji.id),
            "name": "custom",
            "animated": False,
        }
        assert prompt["options"][0]["emoji_id"] == str(emoji.id)

        before = await _get_onboarding(bot, guild.id)

        invalid_ids = (
            {"prompts": [{**_raw_prompt(guild), "id": True}]},
            {"prompts": [{**_raw_prompt(guild), "id": -1}]},
            {"prompts": [{**_raw_prompt(guild), "id": "not-an-id"}]},
            {"prompts": [{**_raw_prompt(guild), "id": 1.5}]},
            {"prompts": [{k: v for k, v in _raw_prompt(guild).items() if k != "id"}]},
            {
                "prompts": [
                    {
                        **_raw_prompt(guild),
                        "options": [{**_raw_prompt(guild)["options"][0], "id": "bad"}],
                    }
                ]
            },
        )
        for payload in invalid_ids:
            with pytest.raises(discord.HTTPException) as error:
                await _put_onboarding(bot, guild.id, payload)
            assert error.value.status == 400
            assert error.value.code == 50035
            assert await _get_onboarding(bot, guild.id) == before

        with pytest.raises(mockcord.UnsupportedField) as error:
            await _put_onboarding(
                bot,
                guild.id,
                {"prompts": [{**_raw_prompt(guild), "unexpected": True}]},
            )
        assert error.value.fields == ["unexpected"]
        with pytest.raises(mockcord.UnsupportedField) as error:
            await _put_onboarding(
                bot,
                guild.id,
                {
                    "prompts": [
                        {
                            **_raw_prompt(guild),
                            "options": [{**_raw_prompt(guild)["options"][0], "extra": 1}],
                        }
                    ]
                },
            )
        assert error.value.fields == ["extra"]
        with pytest.raises(mockcord.UnsupportedField) as error:
            await _put_onboarding(
                bot,
                guild.id,
                {
                    "prompts": [
                        {
                            **_raw_prompt(guild),
                            "options": [
                                {
                                    **_raw_prompt(guild)["options"][0],
                                    "emoji": {"name": "x", "id": None, "animated": False, "extra": 1},
                                }
                            ],
                        }
                    ]
                },
            )
        assert error.value.fields == ["extra"]
        assert await _get_onboarding(bot, guild.id) == before


async def test_pycord_onboarding_validation_leaves_state_unchanged():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild, channels = _community_guild(env)
        role = guild.create_role("Role")
        other = env.create_guild("Other", features=["COMMUNITY"])
        other_channel = other.create_text_channel("foreign")
        other_role = other.create_role("Foreign")
        other_emoji = other.create_emoji("foreign")
        await env.settle()
        initial = {
            "prompts": [_raw_prompt(guild, role=role.id)],
            "default_channel_ids": [str(channel.id) for channel in channels],
            "enabled": False,
            "mode": 0,
        }
        await _put_onboarding(bot, guild.id, initial)
        before = await _get_onboarding(bot, guild.id)
        option = _raw_prompt(guild)["options"][0]

        invalid_payloads = (
            {"enabled": 1},
            {"enabled": "true"},
            {"enabled": None},
            {"mode": True},
            {"mode": 2},
            {"mode": "0"},
            {"mode": None},
            {"prompts": "not-a-list"},
            {"prompts": {}},
            {"prompts": [None]},
            {"prompts": ["not-an-object"]},
            {"prompts": [{}]},
            {"prompts": [{**_raw_prompt(guild), "type": 2}]},
            {"prompts": [{**_raw_prompt(guild), "type": True}]},
            {"prompts": [{**_raw_prompt(guild), "title": ""}]},
            {"prompts": [{**_raw_prompt(guild), "title": 3}]},
            {"prompts": [{**_raw_prompt(guild), "single_select": 1}]},
            {"prompts": [{**_raw_prompt(guild), "required": "yes"}]},
            {"prompts": [{**_raw_prompt(guild), "in_onboarding": None}]},
            {"prompts": [{**_raw_prompt(guild), "options": "not-a-list"}]},
            {"prompts": [{**_raw_prompt(guild), "options": [None]}]},
            {"prompts": [{**_raw_prompt(guild), "options": [{"channel_ids": [channels[0].id]}]}]},
            {
                "prompts": [
                    {
                        **_raw_prompt(guild),
                        "options": [{**option, "title": ""}],
                    }
                ]
            },
            {
                "prompts": [
                    {
                        **_raw_prompt(guild),
                        "options": [{**option, "description": 1}],
                    }
                ]
            },
            {
                "prompts": [
                    {
                        **_raw_prompt(guild),
                        "options": [{**option, "channel_ids": "not-a-list"}],
                    }
                ]
            },
            {
                "prompts": [
                    {
                        **_raw_prompt(guild),
                        "options": [{**option, "channel_ids": [True]}],
                    }
                ]
            },
            {
                "prompts": [
                    {
                        **_raw_prompt(guild),
                        "options": [{**option, "role_ids": ["bad"]}],
                    }
                ]
            },
            {
                "prompts": [
                    {
                        **_raw_prompt(guild),
                        "options": [{**option, "channel_ids": [], "role_ids": []}],
                    }
                ]
            },
            {
                "prompts": [
                    {
                        **_raw_prompt(guild),
                        "options": [{**option, "emoji": "not-an-object"}],
                    }
                ]
            },
            {
                "prompts": [
                    {
                        **_raw_prompt(guild),
                        "options": [{**option, "emoji_name": 3}],
                    }
                ]
            },
            {
                "prompts": [
                    {
                        **_raw_prompt(guild),
                        "options": [{**option, "emoji_animated": 1}],
                    }
                ]
            },
            {
                "prompts": [
                    {
                        **_raw_prompt(guild),
                        "options": [
                            {
                                **option,
                                "emoji": {"id": None, "name": "🔥", "animated": False},
                                "emoji_name": "different",
                            }
                        ],
                    }
                ]
            },
            {"default_channel_ids": "not-a-list"},
            {"default_channel_ids": [True]},
            {"default_channel_ids": ["bad"]},
            {"default_channel_ids": [0]},
        )
        for payload in invalid_payloads:
            with pytest.raises(discord.HTTPException) as error:
                await _put_onboarding(bot, guild.id, payload)
            assert error.value.status == 400
            assert error.value.code == 50035
            assert await _get_onboarding(bot, guild.id) == before

        for payload in (
            {
                "prompts": [
                    {
                        **_raw_prompt(guild),
                        "options": [
                            {
                                **option,
                                "channel_ids": [str(other_channel.id)],
                            }
                        ],
                    }
                ]
            },
            {
                "prompts": [
                    {
                        **_raw_prompt(guild),
                        "options": [{**option, "role_ids": [str(other_role.id)]}],
                    }
                ]
            },
        ):
            with pytest.raises(discord.NotFound) as error:
                await _put_onboarding(bot, guild.id, payload)
            assert error.value.code in {10003, 10011}
            assert await _get_onboarding(bot, guild.id) == before

        with pytest.raises(discord.NotFound) as error:
            await _put_onboarding(
                bot,
                guild.id,
                {
                    "prompts": [
                        {
                            **_raw_prompt(guild),
                            "options": [
                                {
                                    **option,
                                    "emoji": {
                                        "id": str(other_emoji.id),
                                        "name": "foreign",
                                        "animated": False,
                                    },
                                    "emoji_id": str(other_emoji.id),
                                    "emoji_name": "foreign",
                                    "emoji_animated": False,
                                }
                            ],
                        }
                    ]
                },
            )
        assert error.value.code == 10014
        assert await _get_onboarding(bot, guild.id) == before

        with pytest.raises(discord.NotFound) as error:
            await _put_onboarding(
                bot,
                guild.id,
                {"default_channel_ids": [str(other_channel.id)]},
            )
        assert error.value.code == 10003
        assert await _get_onboarding(bot, guild.id) == before

        with pytest.raises(mockcord.UnsupportedField) as error:
            await _put_onboarding(bot, guild.id, {"unexpected": True})
        assert error.value.fields == ["unexpected"]
        assert await _get_onboarding(bot, guild.id) == before
        assert await _put_onboarding(bot, guild.id, {}) == before
        assert await _get_onboarding(bot, other.id) == {
            "guild_id": str(other.id),
            "prompts": [],
            "default_channel_ids": [],
            "enabled": False,
            "mode": 0,
        }


async def test_pycord_onboarding_permissions_and_unknown_guild():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild, channels = _community_guild(env)
        await env.settle()
        cached = bot.get_guild(guild.id)
        original = await _get_onboarding(bot, guild.id)
        permissions = _save_permissions(env, guild.id)
        payload = {"enabled": False, "mode": 1}

        _deny_permissions(env, guild.id, "manage_guild")
        with pytest.raises(discord.Forbidden) as error:
            await _put_onboarding(bot, guild.id, payload)
        assert error.value.code == 50013
        with pytest.raises(discord.Forbidden) as error:
            await cached.edit_onboarding(mode=discord.OnboardingMode.advanced)
        assert error.value.code == 50013
        assert await _get_onboarding(bot, guild.id) == original
        assert (await cached.onboarding()).mode is discord.OnboardingMode.default
        _restore_permissions(env, guild.id, permissions)

        _deny_permissions(env, guild.id, "manage_roles")
        with pytest.raises(discord.Forbidden) as error:
            await _put_onboarding(bot, guild.id, payload)
        assert error.value.code == 50013
        with pytest.raises(discord.Forbidden) as error:
            await cached.edit_onboarding(mode=discord.OnboardingMode.advanced)
        assert error.value.code == 50013
        assert await _get_onboarding(bot, guild.id) == original
        _restore_permissions(env, guild.id, permissions)

        unknown_guild = 999999999999999999
        with pytest.raises(discord.NotFound) as error:
            await _get_onboarding(bot, unknown_guild)
        assert error.value.code == 10004
        with pytest.raises(discord.NotFound) as error:
            await _put_onboarding(bot, unknown_guild, {"enabled": False})
        assert error.value.code == 10004
        assert len(channels) == len(guild.channels)


async def test_pycord_onboarding_enablement_constraints():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        no_community = env.create_guild("Plain")
        channels = [no_community.create_text_channel(f"plain-{index}") for index in range(7)]
        await env.settle()
        cached_plain = bot.get_guild(no_community.id)
        with pytest.raises(discord.HTTPException) as error:
            await cached_plain.edit_onboarding(
                default_channels=[cached_plain.get_channel(channel.id) for channel in channels],
                enabled=True,
            )
        assert error.value.status == 400
        assert error.value.code == 50035
        assert (await _get_onboarding(bot, no_community.id))["enabled"] is False
        assert (await _get_onboarding(bot, no_community.id))["default_channel_ids"] == []

        six_guild, six_channels = _community_guild(env, name="Six", channel_count=6)
        await env.settle()
        cached_six = bot.get_guild(six_guild.id)
        with pytest.raises(discord.HTTPException) as error:
            await cached_six.edit_onboarding(
                default_channels=[cached_six.get_channel(channel.id) for channel in six_channels],
                enabled=True,
            )
        assert error.value.status == 400
        assert error.value.code == 50035
        assert (await _get_onboarding(bot, six_guild.id))["enabled"] is False

        guild = env.create_guild("Gated", features=["COMMUNITY"])
        blocked = [
            guild.create_text_channel(
                f"blocked-{index}",
                overwrites={
                    guild.default_role: discord.PermissionOverwrite(view_channel=True, send_messages=False)
                },
            )
            for index in range(3)
        ]
        allowed = [guild.create_text_channel(f"allowed-{index}") for index in range(4)]
        extra = [guild.create_text_channel(f"extra-{index}") for index in range(3)]
        await env.settle()
        cached = bot.get_guild(guild.id)
        default_channels = [cached.get_channel(channel.id) for channel in [*blocked, *allowed]]

        with pytest.raises(discord.HTTPException) as error:
            await cached.edit_onboarding(default_channels=default_channels, enabled=True)
        assert error.value.status == 400
        assert error.value.code == 50035
        assert (await _get_onboarding(bot, guild.id))["enabled"] is False

        with pytest.raises(discord.HTTPException) as error:
            await _put_onboarding(
                bot,
                guild.id,
                {
                    "default_channel_ids": [str(channel.id) for channel in [*blocked, *allowed[:1]]],
                    "enabled": True,
                    "mode": 1,
                    "prompts": [
                        {
                            **_raw_prompt(guild, channel=extra[0].id),
                        }
                    ],
                },
            )
        assert error.value.status == 400
        assert error.value.code == 50035

        default_six = [cached.get_channel(channel.id) for channel in [*allowed, *blocked[:2]]]
        option_prompt = discord.OnboardingPrompt(
            type=discord.PromptType.multiple_choice,
            title="Pick extra",
            options=[
                discord.PromptOption(
                    title="Extra channel",
                    channels=[cached.get_channel(extra[0].id)],
                )
            ],
            single_select=True,
            required=False,
            in_onboarding=True,
        )
        with pytest.raises(discord.HTTPException) as error:
            await cached.edit_onboarding(
                prompts=[option_prompt],
                default_channels=default_six,
                enabled=True,
                mode=discord.OnboardingMode.default,
            )
        assert error.value.status == 400
        assert error.value.code == 50035
        assert (await _get_onboarding(bot, guild.id))["default_channel_ids"] == []

        disabled = await cached.edit_onboarding(
            prompts=[option_prompt],
            default_channels=default_six,
            enabled=False,
            mode=discord.OnboardingMode.advanced,
        )
        await env.settle()
        assert disabled.enabled is False
        assert disabled.mode is discord.OnboardingMode.advanced
        assert len(disabled.default_channel_ids) == 6

        enabled = await cached.edit_onboarding(
            default_channels=default_six,
            enabled=True,
            mode=discord.OnboardingMode.advanced,
        )
        await env.settle()
        assert enabled.enabled is True
        assert enabled.mode is discord.OnboardingMode.advanced
        assert len(enabled.default_channel_ids) == 6

        before = await _get_onboarding(bot, guild.id)
        with pytest.raises(discord.HTTPException) as error:
            await cached.edit_onboarding(default_channels=default_channels[:2])
        assert error.value.status == 400
        assert error.value.code == 50035
        assert await _get_onboarding(bot, guild.id) == before

        disabled_again = await cached.edit_onboarding(
            default_channels=default_channels[:2],
            enabled=False,
        )
        assert disabled_again.enabled is False
        assert len(disabled_again.default_channel_ids) == 2


async def test_pycord_onboarding_audit_reason_and_changes():
    bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(bot) as env:
        guild, channels = _community_guild(env)
        role = guild.create_role("Role")
        await env.settle()
        cached = bot.get_guild(guild.id)
        prompt = _raw_prompt(guild, role=role.id)
        await _put_onboarding(
            bot,
            guild.id,
            {
                "prompts": [prompt],
                "default_channel_ids": [str(channel.id) for channel in channels],
                "enabled": True,
                "mode": 0,
            },
            reason="onboarding audit reason",
        )
        await env.settle()
        entries = [entry async for entry in cached.audit_logs(limit=10)]
        updates = [entry for entry in entries if entry.action is discord.AuditLogAction.onboarding_update]
        assert updates
        update = updates[0]
        assert update.target.id == guild.id
        assert update.reason == "onboarding audit reason"
        assert update.before.enabled is False
        assert update.after.enabled is True
        assert update.before.default_channel_ids == []
        assert update.after.default_channel_ids == [str(channel.id) for channel in channels]
        assert update.before.prompts == []
        assert update.after.prompts[0]["id"] == "101"
        assert update.after.prompts[0]["title"] == "Choose"

        count = len(env.backend.get_guild(guild.id).audit_log_entries)
        await _put_onboarding(bot, guild.id, {})
        assert len(env.backend.get_guild(guild.id).audit_log_entries) == count

        await cached.edit_onboarding(enabled=False, reason="disable onboarding")
        await env.settle()
        entries = [entry async for entry in cached.audit_logs(limit=10)]
        updates = [entry for entry in entries if entry.action is discord.AuditLogAction.onboarding_update]
        update = updates[0]
        assert update.reason == "disable onboarding"
        assert update.before.enabled is True
        assert update.after.enabled is False


async def test_pycord_onboarding_isolated_between_guilds_and_worlds():
    first_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(first_bot) as first:
        first_guild, first_channels = _community_guild(first, name="First")
        second_guild, second_channels = _community_guild(first, name="Second")
        await first.settle()
        first_cached = first_bot.get_guild(first_guild.id)
        second_cached = first_bot.get_guild(second_guild.id)
        await first_cached.edit_onboarding(
            prompts=[
                discord.OnboardingPrompt(
                    type=discord.PromptType.multiple_choice,
                    title="First question",
                    options=[
                        discord.PromptOption(
                            title="First option",
                            channels=[first_cached.get_channel(first_channels[0].id)],
                        )
                    ],
                    single_select=False,
                    required=True,
                    in_onboarding=True,
                )
            ],
            default_channels=[first_cached.get_channel(channel.id) for channel in first_channels],
            enabled=True,
        )
        await first.settle()
        assert (await _get_onboarding(first_bot, first_guild.id))["enabled"] is True
        assert (await _get_onboarding(first_bot, second_guild.id)) == {
            "guild_id": str(second_guild.id),
            "prompts": [],
            "default_channel_ids": [],
            "enabled": False,
            "mode": 0,
        }

        await second_cached.edit_onboarding(
            prompts=[
                discord.OnboardingPrompt(
                    type=discord.PromptType.dropdown,
                    title="Second question",
                    options=[
                        discord.PromptOption(
                            title="Second option",
                            channels=[second_cached.get_channel(second_channels[0].id)],
                        )
                    ],
                    single_select=True,
                    required=False,
                    in_onboarding=False,
                )
            ],
            mode=discord.OnboardingMode.advanced,
        )
        await first.settle()
        first_raw = await _get_onboarding(first_bot, first_guild.id)
        second_raw = await _get_onboarding(first_bot, second_guild.id)
        assert first_raw["prompts"][0]["title"] == "First question"
        assert first_raw["enabled"] is True
        assert first_raw["mode"] == 0
        assert first_raw["default_channel_ids"] == [str(channel.id) for channel in first_channels]
        assert second_raw["prompts"][0]["title"] == "Second question"
        assert second_raw["enabled"] is False
        assert second_raw["mode"] == 1
        assert second_raw["default_channel_ids"] == []

    second_bot = discord.Bot(intents=discord.Intents.default())
    async with mockcord.run(second_bot) as second:
        world_guild, world_channels = _community_guild(second, name="New world")
        await second.settle()
        assert await _get_onboarding(second_bot, world_guild.id) == {
            "guild_id": str(world_guild.id),
            "prompts": [],
            "default_channel_ids": [],
            "enabled": False,
            "mode": 0,
        }
        world_cached = second_bot.get_guild(world_guild.id)
        await world_cached.edit_onboarding(
            default_channels=[world_cached.get_channel(channel.id) for channel in world_channels],
            enabled=True,
        )
        assert (await _get_onboarding(second_bot, world_guild.id))["enabled"] is True
