# backend/database.py
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, declarative_base
from dotenv import load_dotenv

load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    raise RuntimeError("DATABASE_URL is not set (expected MySQL, e.g. mysql+pymysql://app:app@db:3306/appdb)")
if not DATABASE_URL.startswith("mysql+pymysql://"):
    raise RuntimeError(f"Expected a MySQL URL (mysql+pymysql://...), got: {DATABASE_URL}")

# MySQL engine (pool_pre_ping helps with dropped connections)
engine = create_engine(
    DATABASE_URL,
    echo=False,
    pool_pre_ping=True,
)

SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
Base = declarative_base()

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
