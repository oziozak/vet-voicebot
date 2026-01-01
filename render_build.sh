#!/usr/bin/env bash
# exit on error
set -e

echo "--> Veritabanı migrasyonu başlatılıyor..."
set +e
MIGRATE_OUT="$(alembic upgrade head 2>&1)"
MIGRATE_CODE=$?
set -e

if [ $MIGRATE_CODE -ne 0 ]; then
  echo "$MIGRATE_OUT"

  # If the DB schema already exists but alembic_version is behind/incorrect,
  # initial migration may fail with DuplicateTableError (e.g. relation "clinics" already exists).
  # In that case, stamp to the initial schema revision and re-run upgrade to apply only newer migrations.
  if echo "$MIGRATE_OUT" | grep -qE "DuplicateTableError|relation \"clinics\" already exists"; then
    echo "--> DB şeması zaten var görünüyor; alembic versiyonu damgalanıyor (b58b3ce27d19) ve tekrar deneniyor..."
    alembic stamp b58b3ce27d19
    alembic upgrade head
  else
    echo "==> Migration failed"
    exit $MIGRATE_CODE
  fi
else
  echo "$MIGRATE_OUT"
fi

echo "--> Veritabanı başlangıç verileri (seed) yükleniyor..."
python migrate.py

echo "--> Pre-deploy script başarıyla tamamlandı."