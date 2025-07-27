import pandas as pd
import logging
from sqlalchemy.orm import Session
from database import SessionLocal, engine, Base, User, Pet, Service, create_tables

logger = logging.getLogger(__name__)


def run_migration():
    """
    Veritabanını SQLAlchemy kullanarak tam olarak kurar:
    1. Tüm tabloların şemasını oluşturur.
    2. CSV'den hizmet ve fiyat bilgilerini 'services' tablosuna aktarır.
    3. Testler için örnek kullanıcı ve hayvan verisi ekler.
    """
    print("SQLAlchemy veritabanı kurulumu başlatılıyor...")

    # Adım 1: Tablo şemasını oluştur.
    # Bu fonksiyon yeni database.py'de Base.metadata.create_all(bind=engine) komutunu çalıştırır.
    print("Tablo şeması kontrol ediliyor ve oluşturuluyor...")
    create_tables()
    print("✅ Tablo şeması hazır.")

    # Adım 2: CSV'den 'services' tablosunu doldur.
    try:
        print("\nCSV dosyasından hizmet verileri okunuyor...")
        CSV_PATH = "/Users/ozanozak/Downloads/muayene.csv"  # Bu yolun doğru olduğundan emin olun
        df = pd.read_csv(CSV_PATH)
        df.columns = [col.strip().lower().replace(" ", "_") for col in df.columns]

        # Pandas'ın to_sql fonksiyonu doğrudan SQLAlchemy engine ile çalışabilir!
        # if_exists='replace' eski verileri siler ve yenilerini ekler.
        df.to_sql('services', engine, if_exists='replace', index=False)
        print("✅ Hizmet verileri CSV'den veritabanına başarıyla aktarıldı.")
    except FileNotFoundError:
        print(f"❌ HATA: Belirtilen CSV dosyası bulunamadı: {CSV_PATH}")
    except Exception as e:
        print(f"❌ CSV verileri aktarılırken hata oluştu: {e}")

    # Adım 3: Testler için örnek kullanıcı ve hayvan verisi ekle.
    db: Session = SessionLocal()
    try:
        print("\nTest için örnek kullanıcı ve hayvan verisi ekleniyor...")

        # Önce Ozan Özak kullanıcısı var mı diye kontrol et
        test_user = db.query(User).filter(User.email == 'ozanozak@hotmail.com').first()

        if not test_user:
            # Eğer kullanıcı yoksa, oluştur.
            test_user = User(full_name='Ozan Özak', email='ozanozak@hotmail.com')
            db.add(test_user)
            db.commit()
            db.refresh(test_user)
            print("-> Örnek kullanıcı 'Ozan Özak' eklendi.")

            # Bu kullanıcıya ait Pamuk adında bir hayvan var mı diye kontrol et
            test_pet = db.query(Pet).filter(Pet.user_id == test_user.id, Pet.pet_name == 'Pamuk').first()
            if not test_pet:
                # Eğer hayvan yoksa, oluştur.
                new_pet = Pet(user_id=test_user.id, pet_name='Pamuk', species='kedi')
                db.add(new_pet)
                db.commit()
                print("-> Örnek hayvan 'Pamuk' eklendi.")
            else:
                print("-> Örnek hayvan 'Pamuk' zaten mevcut.")
        else:
            print("-> Örnek kullanıcı 'Ozan Özak' zaten mevcut.")

        print("✅ Örnek veriler başarıyla eklendi veya zaten mevcuttu.")

    except Exception as e:
        print(f"❌ Örnek veriler eklenirken hata oluştu: {e}")
        db.rollback()  # Hata durumunda işlemi geri al
    finally:
        db.close()  # Oturumu her zaman kapat


if __name__ == "__main__":
    run_migration()
    print("\nKurulum tamamlandı.")