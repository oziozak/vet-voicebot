import pytest
import pytest_asyncio
import asyncio
import os

# Set test environment before importing app/settings
os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("DEBUG", "true")

from main import app
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.pool import StaticPool
from sqlalchemy.orm import sessionmaker
from database import Base # Ana veritabanı modellerinizin Base'ini import edin
from database import get_async_session as _real_get_async_session

# Testler için bellekte (in-memory) çalışan bir SQLite veritabanı motoru oluştur
TEST_DATABASE_URL = "sqlite+aiosqlite:///./test.db"
engine = create_async_engine(TEST_DATABASE_URL,
                             poolclass=StaticPool,)
TestingSessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)

@pytest.fixture(scope="session")
def event_loop():
    """Tüm test oturumu için tek bir event loop oluşturur."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()

@pytest_asyncio.fixture(scope="function")
async def db_session() -> AsyncSession:
    """Her test için temiz bir veritabanı oturumu ve tabloları oluşturur."""

    async with engine.begin() as conn:
        # Tüm tabloları oluştur
        await conn.run_sync(Base.metadata.create_all)

    async with TestingSessionLocal() as session:
        yield session # Testin çalışması için oturumu ver

    async with engine.begin() as conn:
        # Test bittikten sonra tüm tabloları sil
        await conn.run_sync(Base.metadata.drop_all)

@pytest.fixture(autouse=True, scope="function")
def override_fastapi_db_dep():
    async def _override():
        async with TestingSessionLocal() as session:
            yield session
    app.dependency_overrides[_real_get_async_session] = _override
    yield
    app.dependency_overrides.clear()
