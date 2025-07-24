#CSV'deki veriyi veritabanına tek seferlik aktarmak için
import pandas as pd
import database
import sqlite3
import config
import logging

logger = logging.getLogger(__name__)

def run_migration():
    """
    Veritabanını tam olarak kurar:
    1. Tüm tabloların şemasını oluşturur (users, pets, services).
    2. CSV'den hizmet ve fiyat bilgilerini 'services' tablosuna aktarır.
    3. Testler için örnek kullanıcı ve hayvan verisi ekler.
    """

    print("Veritabanı kurulumu başlatılıyor...")

    # Adım 1: Tüm tabloların (users, pets, services) var olduğundan emin ol.

    print("Tablo şeması kontrol ediliyor ve oluşturuluyor...")
    database.create_tables()
    print("✅ Tablo şeması hazır.")

    # Adım 2: CSV'den 'services' tablosunu doldur.

    try:
        print("\nCSV dosyasından hizmet verileri okunuyor...")
        # Lütfen CSV dosyanızın tam yolunu buraya doğru bir şekilde yazın
        CSV_PATH = "/Users/ozanozak/Downloads/muayene.csv"
        df = pd.read_csv(CSV_PATH)
        # Sütun adlarını veritabanına uygun hale getir
        df.columns = [col.strip().lower().replace(" ", "_") for col in df.columns]

        conn = database.get_db_connection()
        # if_exists='replace' eski verileri siler ve yenilerini ekler.
        df.to_sql('services', conn, if_exists='replace', index=False)
        conn.close()
        print("✅ Hizmet verileri CSV'den veritabanına başarıyla aktarıldı.")
    except FileNotFoundError:
        print(f"❌ HATA: Belirtilen CSV dosyası bulunamadı: {CSV_PATH}")
    except Exception as e:
        print(f"❌ CSV verileri aktarılırken hata oluştu: {e}")

        # Adım 3: Testler için örnek kullanıcı ve hayvan verisi ekle.
    try:
        print("\nTest için örnek kullanıcı ve hayvan verisi ekleniyor...")
        conn = database.get_db_connection()
        cursor = conn.cursor()
        # INSERT OR IGNORE, veri zaten varsa hata vermesini engeller.
        cursor.execute("INSERT OR IGNORE INTO users (id, full_name, email) VALUES (?, ?, ?)",
                       (1, 'Ozan Özak', 'ozanozak@hotmail.com'))
        cursor.execute("INSERT OR IGNORE INTO pets (user_id, pet_name, species) VALUES (?, ?, ?)", (1, 'Pamuk', 'kedi'))
        conn.commit()
        conn.close()
        print("✅ Örnek veriler başarıyla eklendi.")
    except sqlite3.Error as e:
        print(f"❌ Örnek veriler eklenirken hata oluştu: {e}")

if __name__ == "__main__":
    run_migration()
    print("\nKurulum tamamlandı.")

