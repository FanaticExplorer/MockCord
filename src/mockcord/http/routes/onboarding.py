"""Guild onboarding flow routes."""

from __future__ import annotations

from typing import Any

from ...backend import errors, serializers
from ...backend.models import OnboardingPrompt, OnboardingPromptOption
from ...backend.permissions import flag
from ...enums import AuditLogAction
from ..router import RequestContext, route


def _snowflake(value: Any, field: str, *, allow_zero: bool = False) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        raise errors.invalid_form_body(f"{field} must be a snowflake")
    if isinstance(value, str) and not value.isdigit():
        raise errors.invalid_form_body(f"{field} must be a snowflake")
    parsed = int(value)
    if parsed < 0 or (parsed == 0 and not allow_zero):
        raise errors.invalid_form_body(f"{field} must be a snowflake")
    return parsed


def _boolean(value: Any, field: str) -> bool:
    if not isinstance(value, bool):
        raise errors.invalid_form_body(f"{field} must be a boolean")
    return value


def _choice(value: Any, field: str, choices: frozenset[int]) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value not in choices:
        allowed = ", ".join(str(choice) for choice in sorted(choices))
        raise errors.invalid_form_body(f"{field} must be one of: {allowed}")
    return value


def _title(value: Any, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise errors.invalid_form_body(f"{field} must be a non-empty string")
    return value


def _snowflake_list(value: Any, field: str) -> list[int]:
    if not isinstance(value, list):
        raise errors.invalid_form_body(f"{field} must be an array of snowflakes")
    return [_snowflake(item, field) for item in value]


def _channels(ctx: RequestContext, guild: Any, value: Any, field: str) -> list[int]:
    channel_ids = _snowflake_list(value, field)
    for channel_id in channel_ids:
        channel = ctx.backend.get_channel(channel_id)
        if channel.guild_id != guild.id:
            raise errors.unknown_channel()
    return channel_ids


def _roles(guild: Any, value: Any, field: str) -> list[int]:
    role_ids = _snowflake_list(value, field)
    for role_id in role_ids:
        if role_id not in guild.roles:
            raise errors.unknown_role()
    return role_ids


def _option_emoji(
    ctx: RequestContext, guild: Any, body: dict[str, Any]
) -> tuple[int | None, str | None, bool]:
    flat_id: int | None = None
    flat_name: str | None = None
    flat_animated = False
    id_present = "emoji_id" in body
    name_present = "emoji_name" in body
    animated_present = "emoji_animated" in body

    if id_present:
        value = body["emoji_id"]
        flat_id = None if value is None else _snowflake(value, "emoji_id")
    if name_present:
        value = body["emoji_name"]
        if value is not None:
            if not isinstance(value, str) or not value:
                raise errors.invalid_form_body("emoji_name must be a non-empty string or null")
            flat_name = value
    if animated_present:
        value = body["emoji_animated"]
        if value is not None:
            flat_animated = _boolean(value, "emoji_animated")
            animated_present = True
        else:
            animated_present = False

    object_id: int | None = None
    object_name: str | None = None
    object_animated = False
    object_present = "emoji" in body and body["emoji"] is not None
    object_animated_present = False
    if object_present:
        raw = body["emoji"]
        if not isinstance(raw, dict):
            raise errors.invalid_form_body("emoji must be an object")
        fields = ctx.fields("id", "name", "animated", body=raw)
        if "id" in fields and fields["id"] is not None:
            object_id = _snowflake(fields["id"], "emoji.id")
        if "name" in fields and fields["name"] is not None:
            object_name = _title(fields["name"], "emoji.name")
        if "animated" in fields:
            object_animated = _boolean(fields["animated"], "emoji.animated")
            object_animated_present = True

    if object_present:
        if id_present and flat_id != object_id:
            raise errors.invalid_form_body("emoji_id disagrees with emoji.id")
        if name_present and flat_name != object_name:
            raise errors.invalid_form_body("emoji_name disagrees with emoji.name")
        if animated_present and flat_animated != object_animated:
            raise errors.invalid_form_body("emoji_animated disagrees with emoji.animated")

    emoji_id = flat_id if id_present else object_id
    emoji_name = flat_name if name_present else object_name
    emoji_animated = (
        flat_animated if animated_present else object_animated if object_animated_present else False
    )

    if emoji_id is not None:
        emoji = guild.emojis.get(emoji_id)
        if emoji is None:
            raise errors.unknown_emoji()
        if emoji_name is None:
            emoji_name = emoji.name
        if not animated_present and not object_animated_present:
            emoji_animated = emoji.animated
    elif emoji_name is not None:
        emoji_animated = emoji_animated if (animated_present or object_animated_present) else False
    return emoji_id, emoji_name, emoji_animated


def _parse_option(
    ctx: RequestContext,
    guild: Any,
    item: Any,
    *,
    prompt_index: int,
    option_index: int,
    used_option_ids: set[int],
    missing_option_ids: list[OnboardingPromptOption],
) -> OnboardingPromptOption:
    label = f"prompts[{prompt_index}].options[{option_index}]"
    if not isinstance(item, dict):
        raise errors.invalid_form_body(f"{label} must be an object")
    body = ctx.fields(
        "id",
        "title",
        "description",
        "channel_ids",
        "role_ids",
        "emoji",
        "emoji_id",
        "emoji_name",
        "emoji_animated",
        body=item,
    )
    if "title" not in body:
        raise errors.invalid_form_body(f"{label} requires title")
    title = _title(body["title"], f"{label}.title")
    description = body.get("description")
    if description is not None and not isinstance(description, str):
        raise errors.invalid_form_body(f"{label}.description must be a string or null")
    channel_ids = (
        _channels(ctx, guild, body["channel_ids"], f"{label}.channel_ids") if "channel_ids" in body else []
    )
    role_ids = _roles(guild, body["role_ids"], f"{label}.role_ids") if "role_ids" in body else []
    if not channel_ids and not role_ids:
        raise errors.invalid_form_body(f"{label} must assign at least one channel or role")
    option_id = 0
    if "id" in body and body["id"] is not None:
        option_id = _snowflake(body["id"], f"{label}.id", allow_zero=True)
        used_option_ids.add(option_id)
    emoji_id, emoji_name, emoji_animated = _option_emoji(ctx, guild, body)
    option = OnboardingPromptOption(
        id=option_id,
        title=title,
        description=description,
        channel_ids=channel_ids,
        role_ids=role_ids,
        emoji_id=emoji_id,
        emoji_name=emoji_name,
        emoji_animated=emoji_animated,
    )
    if "id" not in body or body["id"] is None:
        missing_option_ids.append(option)
    return option


def _parse_prompt(
    ctx: RequestContext,
    guild: Any,
    item: Any,
    *,
    prompt_index: int,
    used_prompt_ids: set[int],
    used_option_ids: set[int],
    missing_option_ids: list[OnboardingPromptOption],
    duplicate_prompts: list[OnboardingPrompt],
) -> OnboardingPrompt:
    label = f"prompts[{prompt_index}]"
    if not isinstance(item, dict):
        raise errors.invalid_form_body(f"{label} must be an object")
    body = ctx.fields(
        "id",
        "type",
        "options",
        "title",
        "single_select",
        "required",
        "in_onboarding",
        body=item,
    )
    required = ("id", "type", "options", "title", "single_select", "required", "in_onboarding")
    missing = [field for field in required if field not in body]
    if missing:
        raise errors.invalid_form_body(f"{label} requires {', '.join(missing)}")
    prompt_id = _snowflake(body["id"], f"{label}.id", allow_zero=True)
    duplicate_prompt = prompt_id in used_prompt_ids
    used_prompt_ids.add(prompt_id)
    prompt_type = _choice(body["type"], f"{label}.type", frozenset({0, 1}))
    title = _title(body["title"], f"{label}.title")
    if not isinstance(body["options"], list):
        raise errors.invalid_form_body(f"{label}.options must be an array")
    options = [
        _parse_option(
            ctx,
            guild,
            option,
            prompt_index=prompt_index,
            option_index=option_index,
            used_option_ids=used_option_ids,
            missing_option_ids=missing_option_ids,
        )
        for option_index, option in enumerate(body["options"])
    ]
    prompt = OnboardingPrompt(
        id=prompt_id,
        type=prompt_type,
        title=title,
        options=options,
        single_select=_boolean(body["single_select"], f"{label}.single_select"),
        required=_boolean(body["required"], f"{label}.required"),
        in_onboarding=_boolean(body["in_onboarding"], f"{label}.in_onboarding"),
    )
    if duplicate_prompt:
        duplicate_prompts.append(prompt)
    return prompt


def _everyone_can_send(ctx: RequestContext, guild: Any, channel_id: int) -> bool:
    channel = ctx.backend.get_channel(channel_id)
    permissions = guild.everyone_role.permissions
    overwrite = next((item for item in channel.overwrites if item.target_id == guild.id), None)
    if overwrite is not None:
        permissions = (permissions & ~overwrite.deny) | overwrite.allow
    required = flag("view_channel") | flag("send_messages")
    return permissions & required == required


def _validate_enablement(
    ctx: RequestContext,
    guild: Any,
    *,
    prompts: list[OnboardingPrompt],
    default_channel_ids: list[int],
    enabled: bool,
    mode: int,
) -> None:
    if not enabled:
        return
    if "COMMUNITY" not in guild.features:
        raise errors.invalid_form_body("Onboarding requires the COMMUNITY guild feature to be enabled")
    effective = set(default_channel_ids)
    if mode == 1:
        for prompt in prompts:
            for option in prompt.options:
                effective.update(option.channel_ids)
    allowed = sum(1 for channel_id in effective if _everyone_can_send(ctx, guild, channel_id))
    if len(effective) < 7 or allowed < 5:
        raise errors.invalid_form_body(
            "Enabling onboarding requires at least 7 channels and at least 5 where @everyone can view and send messages"
        )


@route("GET", "/guilds/{guild_id}/onboarding")
def get_guild_onboarding(ctx: RequestContext) -> Any:
    guild = ctx.backend.get_guild(ctx.int_arg("guild_id"))
    return serializers.onboarding_payload(guild)


@route("PUT", "/guilds/{guild_id}/onboarding")
def edit_guild_onboarding(ctx: RequestContext) -> Any:
    backend = ctx.backend
    guild_id = ctx.int_arg("guild_id")
    guild = backend.get_guild(guild_id)
    ctx.require_guild_permissions(guild_id, "manage_guild", "manage_roles")
    body = ctx.fields("prompts", "default_channel_ids", "enabled", "mode")
    used_prompt_ids: set[int] = set()
    used_option_ids: set[int] = set()
    missing_option_ids: list[OnboardingPromptOption] = []
    duplicate_prompts: list[OnboardingPrompt] = []
    parsed_prompts: list[OnboardingPrompt] | None = None
    parsed_default_channels: list[int] | None = None
    parsed_enabled: bool | None = None
    parsed_mode: int | None = None
    if "prompts" in body:
        if not isinstance(body["prompts"], list):
            raise errors.invalid_form_body("prompts must be an array")
        parsed_prompts = [
            _parse_prompt(
                ctx,
                guild,
                prompt,
                prompt_index=index,
                used_prompt_ids=used_prompt_ids,
                used_option_ids=used_option_ids,
                missing_option_ids=missing_option_ids,
                duplicate_prompts=duplicate_prompts,
            )
            for index, prompt in enumerate(body["prompts"])
        ]
    if "default_channel_ids" in body:
        parsed_default_channels = _channels(ctx, guild, body["default_channel_ids"], "default_channel_ids")
    if "enabled" in body:
        parsed_enabled = _boolean(body["enabled"], "enabled")
    if "mode" in body:
        parsed_mode = _choice(body["mode"], "mode", frozenset({0, 1}))

    current = guild.onboarding
    prompts = parsed_prompts if parsed_prompts is not None else current.prompts
    default_channel_ids = (
        parsed_default_channels if parsed_default_channels is not None else current.default_channel_ids
    )
    enabled = parsed_enabled if parsed_enabled is not None else current.enabled
    mode = parsed_mode if parsed_mode is not None else current.mode
    _validate_enablement(
        ctx,
        guild,
        prompts=prompts,
        default_channel_ids=default_channel_ids,
        enabled=enabled,
        mode=mode,
    )

    occupied = used_prompt_ids | used_option_ids
    for option in missing_option_ids:
        option_id = backend.snowflake()
        while option_id in occupied:
            option_id = backend.snowflake()
        option.id = option_id
        occupied.add(option_id)
    for prompt in duplicate_prompts:
        prompt_id = backend.snowflake()
        while prompt_id in occupied:
            prompt_id = backend.snowflake()
        prompt.id = prompt_id
        occupied.add(prompt_id)

    changes: dict[str, Any] = {}
    if parsed_prompts is not None:
        changes["prompts"] = parsed_prompts
    if parsed_default_channels is not None:
        changes["default_channel_ids"] = parsed_default_channels
    if parsed_enabled is not None:
        changes["enabled"] = parsed_enabled
    if parsed_mode is not None:
        changes["mode"] = parsed_mode
    old_payload = dict(serializers.onboarding_payload(guild))
    backend.edit_guild_onboarding(guild_id, changes)
    new_payload = dict(serializers.onboarding_payload(guild))
    audit_changes = [
        {"key": key, "old_value": old_payload[key], "new_value": new_payload[key]}
        for key in ("prompts", "default_channel_ids", "enabled", "mode")
        if old_payload[key] != new_payload[key]
    ]
    if audit_changes:
        backend.record_audit_log(
            guild_id,
            AuditLogAction.ONBOARDING_UPDATE,
            target_id=guild_id,
            changes=audit_changes,
            reason=ctx.reason,
        )
    return serializers.onboarding_payload(guild)
