import pytest_asyncio

from .bot import create_bot


@pytest_asyncio.fixture
async def mockcord_bot():
    """The bot under test — picked up by mockcord's `mockcord_env` fixture."""
    return create_bot()
