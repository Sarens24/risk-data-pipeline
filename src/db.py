import os

from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

load_dotenv()  # reads .env into environment variables


def get_engine() -> Engine:
    """Return a SQLAlchemy engine for the riskdata database."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set. Check your .env file.")
    return create_engine(url, future=True)