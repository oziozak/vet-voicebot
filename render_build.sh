#!/usr/bin/env bash
# exit on error
set -e

echo "--> Veritabanı migrasyonu başlatılıyor..."
alembic upgrade head

echo "--> Veritabanı başlangıç verileri (seed) yükleniyor..."
python migrate.py

echo "--> Pre-deploy script başarıyla tamamlandı."