from langgraph.checkpoint.mongodb import MongoDBSaver
from pymongo import MongoClient

from .settings import Settings


def create_checkpointer(settings: Settings) -> MongoDBSaver:
    client = MongoClient(settings.mongodb_uri, tz_aware=True)
    return MongoDBSaver(client, db_name=settings.agents_database)
