import os
from dotenv import load_dotenv
from sqlalchemy import create_engine, Column, Integer, String, ForeignKey, func
from sqlalchemy.orm import sessionmaker, relationship, declarative_base
from typing import List
import logging

logger = logging.getLogger(__name__)
load_dotenv()

# --- 1. SQLAlchemy Kurulumu ---
DATABASE_URL = os.getenv("DATABASE_URL")
if not DATABASE_URL:
    # Yerel geliştirme için SQLite fallback (isteğe bağlı)
    logger.warning("DATABASE_URL bulunamadı, yerel SQLite veritabanı kullanılacak.")
    DATABASE_URL = "sqlite:///./vet_clinic.db"

engine = create_engine(DATABASE_URL) # Veritabanı motorunu oluştur
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine) # Veritabanı oturumlarını yönetmek için bir SessionLocal sınıfı oluştur
Base = declarative_base() # Modellerimizin miras alacağı temel sınıf

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    full_name = Column(String)
    phone_number = Column(String, unique=True, index=True, nullable=True)
    email = Column(String, unique=True, index=True, nullable=False)
    pets = relationship("Pet", back_populates="owner")

class Pet(Base):
    __tablename__ = "pets"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    pet_name = Column(String, nullable=False)
    species = Column(String)
    owner = relationship("User", back_populates="pets")

class Service(Base):
    __tablename__ = "services"
    id = Column(Integer, primary_key=True, index=True)
    service_name = Column(String, unique=True, index=True, nullable=False)
    price_for_cats = Column(String)
    price_for_dogs = Column(String)
    price_for_birds = Column(String)
    price_for_reptilians = Column(String)
    price_for_rodents = Column(String)
    price_for_exotic_animals = Column(String)


def get_db():
    """Dependency Injection için veritabanı oturumu sağlar."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def create_tables():
    """Veritabanı tablolarını (şemayı) oluşturur."""
    logger.info("SQLAlchemy modellerine göre tablolar oluşturuluyor...")
    Base.metadata.create_all(bind=engine)
    logger.info("✅ Tablolar başarıyla oluşturuldu veya zaten mevcuttu.")

def get_service_price(db, service_name: str, animal_column: str) -> str | None:
    """
    Verilen hizmet adı ve hayvan türü sütunu için veritabanından fiyatı sorgular.
    """

    service = db.query(Service).filter(Service.service_name == service_name).one_or_none()
    if service:
        return getattr(service, animal_column, None)
    return None

def get_all_service_names(db) -> List[str]:
    """Veritabanındaki tüm hizmet adlarını bir liste olarak döndürür."""
    results = db.query(Service.service_name).all()
    #gelen sonuç tuple bunu list'e çeviriyoruz
    return  [item[0] for item in results]


def find_or_create_user(db, email: str, name: str = None) -> User:
    """Verilen e-postaya sahip bir kullanıcı arar, bulamazsa yenisini oluşturur."""
    user = db.query(User).filter(User.email == email).first()

    if user:
        logger.info(f"ℹ️ Mevcut kullanıcı bulundu: ID {user.id}")
        # Eğer kullanıcı varsa ama ismi boşsa ve yeni isim verildiyse güncelle
        if not user.full_name and name:
            user.full_name = name
            db.commit()
        return user

    else:
        # Kullanıcı bulunamadı, yenisini oluştur
        logger.info(f"ℹ️ Yeni kullanıcı oluşturuluyor: {email}")
        new_user = User(email=email, full_name=name)
        db.add(new_user)
        db.commit()
        db.refresh(new_user)
        logger.info(f"✅ Yeni kullanıcı oluşturuldu: ID {new_user.id}")
        return new_user



def find_or_create_pet(db, user_id: int, pet_name: str, species: str) -> Pet:
    """
    Belirli bir kullanıcı için verilen isimde bir hayvan arar.
    Bulamazsa, yeni bir hayvan oluşturur. Her durumda hayvanın ID'sini döndürür.
    """

    pet = db.query(Pet).filter(Pet.user_id == user_id,
                               func.lower(Pet.pet_name) == pet_name.lower()).first()

    if pet:
        logger.info(f"ℹ️ Mevcut hayvan bulundu: ID {pet.id} ({pet_name})")
        return pet
    else:
        # Hayvan bulunamadı, yenisini oluştur
        logger.info(f"ℹ️ Yeni hayvan kaydediliyor: {pet_name} ({species})")
        new_pet = Pet(user_id=user_id, pet_name=pet_name, species=species)
        db.add(new_pet)
        db.commit()
        db.refresh(new_pet)
        logger.info(f"✅ Yeni hayvan kaydedildi: ID {new_pet.id}")
        return new_pet

def get_user_pets(db, user_id: int) -> List[Pet]:
    """Verilen kullanıcı ID'sine ait tüm hayvanları listeler."""
    return db.query(Pet).filter(Pet.user_id == user_id).all()

def find_user_by_name (db, full_name: str) -> User | None:
    """
    Verilen isme sahip bir kullanıcıyı arar (büyük/küçük harf duyarsız).
    """

    # .ilike() metodu, büyük/küçük harf duyarsız bir LIKE sorgusu yapar.
    return db.query(User).filter(User.full_name.ilike(f'%{full_name}%')).first()

def find_users_by_pet_name (db, pet_name: str) -> List[User]:
    """
    Verilen hayvan adına sahip olan tüm kullanıcıları (sahipleri) bulur.
    """
    return db.query(Pet).filter(Pet.pet_name.ilike(f'%{pet_name}%')).all()

# Bu dosya doğrudan çalıştırıldığında (python database.py),
# create_tables fonksiyonunu çağırarak veritabanını ve tabloları hazırlar.
if __name__ == "__main__":
    create_tables()
