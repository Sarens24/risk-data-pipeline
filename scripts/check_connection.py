from sqlalchemy import text

from src.db import get_engine

engine = get_engine()
with engine.connect() as conn:
    user, db, version = conn.execute(
        text("SELECT current_user, current_database(), version()")
    ).one()

print(f"Connected as {user} to {db}")
print(version)