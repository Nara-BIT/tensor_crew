import os
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.orm import declarative_base

# Fallback URL for local scripts if needed
DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+asyncpg://tensor:tensor_dev@localhost:5432/tensor_crew")

engine = create_async_engine(DATABASE_URL, echo=False)
AsyncSessionLocal = async_sessionmaker(bind=engine, expire_on_commit=False)

Base = declarative_base()
