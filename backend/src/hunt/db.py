from beanie import Document, init_beanie
from motor.motor_asyncio import AsyncIOMotorClient

from hunt.config import get_settings
from hunt.logging import log


_client: AsyncIOMotorClient | None = None


def get_client() -> AsyncIOMotorClient:
    global _client
    if _client is None:
        settings = get_settings()
        _client = AsyncIOMotorClient(settings.mongodb_uri, uuidRepresentation="standard")
    return _client


async def init_db(document_models: list[type[Document]]) -> None:
    settings = get_settings()
    client = get_client()
    db = client[settings.mongodb_db_name]
    await init_beanie(database=db, document_models=document_models)
    log.info("mongodb_connected", db=settings.mongodb_db_name)


async def close_db() -> None:
    global _client
    if _client is not None:
        _client.close()
        _client = None
        log.info("mongodb_closed")
