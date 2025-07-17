import sqlite3
import os

DB_NAME = "vet_clinic.db"

def get_db_connection():
    """Veritabanına bir bağlantı oluşturur ve bu bağlantıyı döndürür."""
    conn = sqlite3.connect(DB_NAME)
    # Sonuçları sözlük gibi (sütun adıyla) erişilebilir yapmak için
    conn.row_factory = sqlite3.Row
    return conn

def create_tables():
    """Veritabanı tablolarını (şemayı) oluşturur."""
    conn = get_db_connection()
    cursor = conn.cursor()

    print("Tablolar oluşturuluyor...")

    # CREATE TABLE IF NOT EXISTS users (
    #     id INTEGER PRIMARY KEY AUTOINCREMENT,
    #     full_name TEXT,
    #     phone_number TEXT UNIQUE,
    #     email TEXT UNIQUE
    # )
    # """)

    # cursor.execute("""
    # CREATE TABLE IF NOT EXISTS pets (
    #     id INTEGER PRIMARY KEY AUTOINCREMENT,
    #     user_id INTEGER,
    #     pet_name TEXT NOT NULL,
    #     species TEXT,
    #     FOREIGN KEY (user_id) REFERENCES users (id)
    # )
    # """)

    conn.commit()
    conn.close()
    print("✅ Tablolar başarıyla oluşturuldu veya zaten mevcuttu.")


# Bu dosya doğrudan çalıştırıldığında (python database.py),
# create_tables fonksiyonunu çağırarak veritabanını ve tabloları hazırlar.
if __name__ == "__main__":
    # Eğer veritabanı dosyası zaten varsa, yanlışlıkla silinmesini önlemek için
    # ve tekrar tekrar tablo oluşturma komutunu çalıştırmamak için basit bir kontrol
    if not os.path.exists(DB_NAME):
        create_tables()
    else:
        print("ℹ️ Veritabanı dosyası zaten mevcut.")
