# Yönetim Script'leri

Bu klasör veritabanı yönetimi için kullanılan script'leri içerir.

## Kurulum Script'leri (setup/)
- `create_test_data.py` - Test verileri oluşturur
- `seed_database.py` - İlk verileri yükler

## Kullanıcı Yönetimi (user_management/)
- `create_user.py` - Yeni kullanıcı oluşturur
- `reset_password.py` - Şifre sıfırlar
- `list_users.py` - Kullanıcıları listeler

## Klinik Yönetimi (clinic_management/)
- `create_clinic.py` - Yeni klinik oluşturur
- `list_clinics.py` - Klinikleri listeler

## Kullanım
Tüm script'ler Python module olarak çalıştırılır:
```bash
python -m scripts.clinic_management.list_clinics
```