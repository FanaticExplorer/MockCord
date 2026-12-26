import pytest_asyncio
from bot import create_bot


@pytest_asyncio.fixture
async def mockcord_bot():
    return create_bot()
