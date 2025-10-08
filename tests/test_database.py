import pytest
from database import find_or_create_user, User
from sqlalchemy.future import select

@pytest.mark.asyncio
async def test_find_or_create_user(db_session):
    """
    find_or_create_user fonksiyonunun davranışını test eder.
    1. İlk çağrıldığında yeni bir kullanıcı oluşturmalı.
    2. Aynı e-posta ile tekrar çağrıldığında mevcut kullanıcıyı döndürmeli.
    """
    test_email = "suleyman@example.com"
    test_name = "Süleyman"

    # --- Senaryo 1: Kullanıcı Oluşturma (Create) ---

    # Fonksiyonu ilk kez çağır
    created_user = await find_or_create_user(db_session, email=test_email, name=test_name)

    # Dönen kullanıcının doğru bilgilere sahip olduğunu doğrula
    assert created_user is not None
    assert created_user.email == test_email
    assert created_user.full_name == test_name

    # --- Senaryo 2: Kullanıcı Bulma (Find/Read) ---

    # Fonksiyonu AYNI e-posta ile ikinci kez çağır
    found_user = await find_or_create_user(db_session, email=test_email, name="Farklı İsim")

    # Dönen kullanıcının, ilk oluşturulan kullanıcıyla aynı ID'ye sahip olduğunu doğrula
    assert found_user.id == created_user.id

    # Fonksiyonun, mevcut kullanıcının adını güncellemediğini de kontrol edebiliriz (mevcut mantığa göre)
    # Eğer güncellenmesini isteseydik, testimiz farklı olurdu.
    assert found_user.full_name == test_name

    # Veritabanında sadece BİR tane bu e-postaya sahip kullanıcı olduğundan emin ol
    result = await db_session.execute(select(User).filter_by(email=test_email))
    users = result.unique().scalars().all()
    assert len(users) == 1