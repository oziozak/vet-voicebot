import sqlite3
import os
import config
import logging

logger = logging.getLogger(__name__)

def get_db_connection():
    """Veritabanına bir bağlantı oluşturur ve bu bağlantıyı döndürür."""
    conn = sqlite3.connect(config.DATABASE["DB_NAME"])
    # Sonuçları sözlük gibi (sütun adıyla) erişilebilir yapmak için
    conn.row_factory = sqlite3.Row
    return conn

def create_tables():
    """Veritabanı tablolarını (şemayı) oluşturur."""
    conn = get_db_connection()
    cursor = conn.cursor()



    logger.info("Tablolar oluşturuluyor...")

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS services (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        service TEXT NOT NULL UNIQUE,
        price_for_cats TEXT,
        price_for_dogs TEXT,
        price_for_birds TEXT,
        price_for_reptilians TEXT,
        price_for_rodents TEXT,
        price_for_exotic_animals TEXT)
    """)

    # YENİ: Kullanıcılar (hayvan sahipleri) tablosu
    cursor.execute("""
                   CREATE TABLE IF NOT EXISTS users
                   (id INTEGER PRIMARY KEY AUTOINCREMENT,
                       full_name TEXT,
                       phone_number TEXT UNIQUE,
                       email TEXT UNIQUE NOT NULL
                   )
                   """)

    cursor.execute("""
    CREATE TABLE IF NOT EXISTS pets (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        pet_name TEXT NOT NULL,
         species TEXT,
         FOREIGN KEY (user_id) REFERENCES users (id)
    )
    """)

    conn.commit()
    conn.close()
    logger.info("✅ Tablolar başarıyla oluşturuldu veya zaten mevcuttu.")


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


def find_or_create_user(email: str, name: str = None) -> int:
    """
    Verilen e-postaya sahip bir kullanıcı arar. Bulamazsa yenisini oluşturur.
    Her durumda kullanıcının ID'sini döndürür.
    """

    conn = get_db_connection()
    cursor = conn.cursor()

    # Önce e-postaya göre kullanıcıyı ara
    cursor.execute("SELECT id FROM users WHERE email = ?", (email,))
    user = cursor.fetchone()

    if user:
        # Kullanıcı bulundu, ID'sini döndür
        user_id = user['id']
        conn.close()
        logger.info(f"ℹ️ Mevcut kullanıcı bulundu: ID {user_id}")
        return user_id
    else:
        # Kullanıcı bulunamadı, yenisini oluştur
        logger.info(f"ℹ️ Yeni kullanıcı oluşturuluyor: {email}")
        cursor.execute("INSERT INTO users (email, full_name) VALUES (?, ?)", (email, name))
        user_id = cursor.lastrowid
        conn.commit()
        conn.close()
        logger.info(f"✅ Yeni kullanıcı oluşturuldu: ID {user_id}")
        return user_id


def find_or_create_pet(user_id: int, pet_name: str, species: str) -> int:
    """
    Belirli bir kullanıcı için verilen isimde bir hayvan arar.
    Bulamazsa, yeni bir hayvan oluşturur. Her durumda hayvanın ID'sini döndürür.
    """

    conn = get_db_connection()
    cursor = conn.cursor()
    # Kullanıcının bu isimde bir hayvanı var mı diye kontrol et
    cursor.execute("SELECT id FROM pets WHERE user_id = ? AND pet_name = ?", (user_id, pet_name))
    pet = cursor.fetchone()

    if pet:
        # Hayvan bulundu, ID'sini döndür
        pet_id = pet['id']
        conn.close()
        logger.info(f"ℹ️ Mevcut hayvan bulundu: ID {pet_id} ({pet_name})")
        return pet_id
    else:
        # Hayvan bulunamadı, yenisini oluştur
        logger.info(f"ℹ️ Yeni hayvan kaydediliyor: {pet_name} ({species})")
        cursor.execute("INSERT INTO pets (user_id, pet_name, species) VALUES (?, ?, ?)",
                       (user_id, pet_name, species))
        pet_id = cursor.lastrowid
        conn.commit()
        conn.close()
        logger.info(f"✅ Yeni hayvan kaydedildi: ID {pet_id}")
        return pet_id

def get_user_pets(user_id: int) -> list:
    """Verilen kullanıcı ID'sine ait tüm hayvanları listeler."""

    conn = get_db_connection()
    cursor = conn.cursor()
    cursor.execute("SELECT pet_name, species FROM pets WHERE user_id = ?", (user_id,))
    pets = cursor.fetchall()
    conn.close()
    return [dict(pet) for pet in pets]

def find_user_by_name (full_name: str) -> dict:
    """
    Verilen isme sahip bir kullanıcıyı arar.
    Kullanıcının tüm bilgilerini (e-posta dahil) bir sözlük olarak döndürür.
    """
    conn = get_db_connection()
    cursor = conn.cursor()
    # İsim eşleşmelerinde büyük/küçük harf duyarlılığını kaldırmak için LIKE ve lower() kullanabiliriz
    cursor.execute("SELECT * FROM users WHERE lower(full_name) LIKE ?", (f'%{full_name.lower()}%',))
    user = cursor.fetchone()
    conn.close()

    if user:
        return dict(user)  # sqlite3.Row objesini sözlüğe çevir
    else:
        return None



def find_users_by_pet_name (pet_name: str) -> list:
    """
       Verilen hayvan adına sahip olan tüm kullanıcıları (sahipleri) bulur.
       Aynı isimde birden fazla hayvan olabileceği için bir liste döndürür.
       """

    conn = get_db_connection()
    cursor = conn.cursor()

    query = """
            SELECT u.*
            FROM users u
            JOIN pets p ON u.id = p.user_id
            WHERE lower(p.pet_name) = ? \
            """

    cursor.execute(query, (pet_name.lower(),))
    users = cursor.fetchall()
    conn.close()
    return [dict(user) for user in users]

# Bu dosya doğrudan çalıştırıldığında (python database.py),
# create_tables fonksiyonunu çağırarak veritabanını ve tabloları hazırlar.
if __name__ == "__main__":
    # Eğer veritabanı dosyası zaten varsa, yanlışlıkla silinmesini önlemek için
    # ve tekrar tekrar tablo oluşturma komutunu çalıştırmamak için basit bir kontrol
    if not os.path.exists(config.DATABASE["DB_NAME"]):
        create_tables()
    else:
        logger.info("ℹ️ Veritabanı dosyası zaten mevcut.")
