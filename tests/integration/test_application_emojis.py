_PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 16  # header is all Pycord inspects


def _raw(env, method, suffix, *, json=None):
    from mockcord.http.router import dispatch

    return dispatch(
        env.backend, method, f"/applications/{env.backend.application_id}/emojis{suffix}", json=json
    )


async def test_application_emoji_crud(env):
    if hasattr(env.bot, "create_application_emoji"):
        created = await env.bot.create_application_emoji(name="party", image=_PNG)
        created_id = created.id
        assert created.name == "party"
    else:
        created = _raw(env, "POST", "", json={"name": "party", "image": "data:image/png;base64,AA=="})
        created_id = int(created["id"])
        assert created["name"] == "party"

    if hasattr(env.bot, "fetch_application_emojis"):
        fetched = await env.bot.fetch_application_emojis()
        assert created_id in {e.id for e in fetched}
    else:
        assert created_id in {int(e["id"]) for e in _raw(env, "GET", "")["items"]}

    if hasattr(env.bot, "fetch_application_emoji"):
        one = await env.bot.fetch_application_emoji(created_id)
        assert one.name == "party"
        await one.edit(name="party2")
        assert (await env.bot.fetch_application_emoji(created_id)).name == "party2"
        await one.delete()
    else:
        assert _raw(env, "GET", f"/{created_id}")["name"] == "party"
        _raw(env, "PATCH", f"/{created_id}", json={"name": "party2"})
        assert _raw(env, "GET", f"/{created_id}")["name"] == "party2"
        _raw(env, "DELETE", f"/{created_id}")

    if hasattr(env.bot, "fetch_application_emojis"):
        assert created_id not in {e.id for e in await env.bot.fetch_application_emojis()}
    else:
        assert created_id not in {int(e["id"]) for e in _raw(env, "GET", "")["items"]}


async def test_edit_without_name_keeps_name(env):
    # Pycord omits unchanged fields, so an edit with no `name` must not crash
    # (previously a KeyError -> 500); the name is left untouched.
    if hasattr(env.bot, "create_application_emoji"):
        created = await env.bot.create_application_emoji(name="keep", image=_PNG)
        emoji_id = created.id
    else:
        created = _raw(env, "POST", "", json={"name": "keep", "image": "data:image/png;base64,AA=="})
        emoji_id = int(created["id"])
    unchanged = env.backend.edit_application_emoji(emoji_id, None)
    assert unchanged.name == "keep"
