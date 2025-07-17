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


def get_service_price(service_name: str, animal_column: str):
    """
    Verilen hizmet adı ve hayvan türü için veritabanından fiyatı sorgular.
    Örnek: get_service_price("muayene", "price_for_cats")
    """

    conn = get_db_connection()
    cursor = conn.cursor()

    query = f"SELECT {animal_column} FROM services WHERE service LIKE ?"

    cursor.execute(query, (f'%{service_name}%',))
    result = cursor.fetchone()
    conn.close()

    if result and result[0]:
        return result[0]
    else:
        return None

def get_all_service_names():
    """Veritabanındaki tüm hizmet adlarını bir liste olarak döndürür."""
    conn = get_db_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT service FROM services")
    services = [row['service'] for row in cursor.fetchall()] #gelen tuple'ı listeye çeviriyoruz
    conn.close()
    return services

# Bu dosya doğrudan çalıştırıldığında (python database.py),
# create_tables fonksiyonunu çağırarak veritabanını ve tabloları hazırlar.
if __name__ == "__main__":
    # Eğer veritabanı dosyası zaten varsa, yanlışlıkla silinmesini önlemek için
    # ve tekrar tekrar tablo oluşturma komutunu çalıştırmamak için basit bir kontrol
    if not os.path.exists(DB_NAME):
        create_tables()
    else:
        print("ℹ️ Veritabanı dosyası zaten mevcut.")
