import pytest
import asyncio
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker
import pytest_asyncio

# Testler için kullanılacak asenkron, hafıza içi veritabanı
from database import Base

TEST_DB_URL = "sqlite+aiosqlite:///:memory:"


@pytest.fixture(scope="session")
def event_loop():
    """Her test oturumu için tek bir asyncio event loop oluşturur."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture(scope="session")
async def db_engine():
    """
    Hafıza içi bir test veritabanı motoru oluşturur ve tüm tabloları kurar.
    Bu fixture, tüm test oturumu boyunca sadece bir kez çalışır.
    """
    engine = create_async_engine(TEST_DB_URL)

    # Veritabanı motoruyla bir bağlantı kur ve tüm tabloları oluştur
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    yield engine

    await engine.dispose()


@pytest_asyncio.fixture()
async def db_session(db_engine):
    """
    Her bir test fonksiyonu için yeni, temiz bir veritabanı oturumu ve
    'transaction' başlatır. Test bitince her şeyi geri alır (rollback).
    """
    async_session_maker = sessionmaker(
        bind=db_engine, class_=AsyncSession, expire_on_commit=False
    )

    # Bir transaction başlat
    connection = await db_engine.connect()
    trans = await connection.begin()

    # Teste bir session ver
    async with async_session_maker(bind=connection) as session:
        yield session

    # Test bittikten sonra transaction'ı geri alarak veritabanını temizle
    await trans.rollback()
    await connection.close()