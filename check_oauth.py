# check_oauth.py
import httpx
import os
import sys

# Render'dan gelen Environment Variable'ları oku
CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET")
REDIRECT_URI = "https://vet-voicebot.onrender.com/auth/google/callback"


def get_token(auth_code: str):
    """Verilen yetki kodu ile Google'dan access token almaya çalışır."""
    print("--- Google Token Testi Başlatıldı ---")
    print(f"CLIENT_ID kullanılıyor: ...{CLIENT_ID[-6:] if CLIENT_ID else 'YOK'}")
    print(f"REDIRECT_URI kullanılıyor: {REDIRECT_URI}")

    if not all([CLIENT_ID, CLIENT_SECRET, auth_code]):
        print("\n!!! HATA: Gerekli tüm bilgiler (CLIENT_ID, CLIENT_SECRET, auth_code) sağlanmadı.")
        return

    token_url = "https://oauth2.googleapis.com/token"
    payload = {
        "code": auth_code,
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "redirect_uri": REDIRECT_URI,
        "grant_type": "authorization_code",
    }

    print("\nGoogle'a gönderilecek payload:")
    print(payload)

    try:
        response = httpx.post(token_url, data=payload)
        response.raise_for_status()  # 4xx veya 5xx hatası varsa exception fırlatır
        print("\n✅ BAŞARILI! Google'dan token başarıyla alındı.")
        print("Gelen yanıt:")
        print(response.json())
    except httpx.HTTPStatusError as e:
        print(f"\n❌ HATA! Google isteği reddetti. Status Code: {e.response.status_code}")
        print("Google'dan gelen detaylı hata mesajı:")
        print(e.response.text)
    except Exception as e:
        print(f"\n❌ BEKLENMEDİK HATA: {e}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Kullanım: python check_oauth.py <GOOGLE'DAN_GELEN_YETKI_KODU>")
        sys.exit(1)

    authorization_code = sys.argv[1]
    get_token(authorization_code)