import asyncio
from logging.config import fileConfig
import sys
import os
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config
from alembic import context
sys.path.insert(0, os.path.realpath(os.path.join(os.path.dirname(__file__), '..')))
from settings import settings
# --- KENDİ MODELLERİMİZİ VE VERİTABANI YOLUNU İÇERİ AKTARMA ---
from database import Base
target_metadata = Base.metadata
# ------------------------------------

# Bu Alembic'in standart yapılandırma kodudur
config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Alembic'in config dosyasına, gerçek veritabanı URL'mizi ekliyoruz
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        # Offline mod için de batch_mode eklemek iyi bir pratiktir
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection):
    """
    Migration'ların çalıştırılacağı ana mantığı içeren yardımcı fonksiyon.
    """
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        # SQLite'ın "ALTER" komutu sınırlamalarını aşmak için batch modunu aktif et
        render_as_batch=True
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    # Alembic'in config dosyasından asenkron bir motor oluşturuyoruz
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())