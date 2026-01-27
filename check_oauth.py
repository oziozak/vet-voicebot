# check_oauth.py - OAuth debugging utility
# WARNING: This is a debugging tool only - do not use in production
import httpx
import os
import sys
from urllib.parse import unquote
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Get credentials from environment variables - NEVER hardcode secrets
CLIENT_ID = os.getenv("GOOGLE_CLIENT_ID")
CLIENT_SECRET = os.getenv("GOOGLE_CLIENT_SECRET")

if not CLIENT_ID or not CLIENT_SECRET:
    print("ERROR: GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET must be set in environment variables or .env file")
    print("Set them in your .env file:")
    print("  GOOGLE_CLIENT_ID=your-client-id")
    print("  GOOGLE_CLIENT_SECRET=your-client-secret")
    sys.exit(1)

REDIRECT_URI = os.getenv("GOOGLE_REDIRECT_URI", "https://vet-voicebot.onrender.com/auth/google/callback")


def get_token(auth_code: str):
    print("--- Google Token Testi Başlatıldı (v3 - Hardcoded) ---")

    decoded_code = unquote(auth_code)
    print(f"Temizlenmiş Kod: {decoded_code}")

    if not all([CLIENT_ID, CLIENT_SECRET, decoded_code]):
        print("\n!!! HATA: Gerekli tüm bilgiler (CLIENT_ID, CLIENT_SECRET, auth_code) sağlanmadı.")
        return

    token_url = "https://oauth2.googleapis.com/token"
    payload = {
        "code": decoded_code,
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "redirect_uri": REDIRECT_URI,
        "grant_type": "authorization_code",
    }

    print("\nGoogle'a gönderilecek payload:")
    print(payload)

    try:
        response = httpx.post(token_url, data=payload)
        response.raise_for_status()
        print("\n✅ BAŞARILI! Google'dan token başarıyla alındı.")
        print("Gelen yanıt:")
        print(response.json())
    except httpx.HTTPStatusError as e:
        print(f"\n❌ HATA! Google isteği reddetti. Status Code: {e.response.status_code}")
        print("Google'dan gelen detaylı hata mesajı:")
        print(e.response.text)
    except Exception as e:
        print(f"❌ BEKLENMEDİK HATA: {e}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Kullanım: python check_oauth.py <GOOGLE'DAN_GELEN_YETKI_KODU>")
        sys.exit(1)

    authorization_code = sys.argv[1]
    get_token(authorization_code)