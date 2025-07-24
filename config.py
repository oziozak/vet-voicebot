import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Audio recording settings
AUDIO = {
    "CHUNK": 1024,
    "FORMAT": "paInt16",
    "CHANNELS": 1,
    "RATE": 44100,
    "SILENCE_THRESHOLD": 1500,
    "SILENCE_DURATION": 3
}

# OpenAI model settings
OPENAI = {
    "MODEL": "gpt-4o-mini",  # Model adını buraya taşıdık
    "TEMPERATURE": 0.0,
    "MAX_TOKENS": 150 # Gerekirse daha uzun cevaplar için biraz artırılabilir
}

# Google TTS settings
GOOGLE_TTS = {
    "LANGUAGE_CODE": "tr-TR",
    "VOICE_NAME": "tr-TR-Standard-B",
    "AUDIO_ENCODING": "MP3"
}

# Calendar settings
CALENDAR = {
    "TIMEZONE": "Europe/Istanbul",
    "DEFAULT_APPOINTMENT_DURATION_MINUTES": 30,
    "APPOINTMENT_SEARCH_HOURS_AHEAD": 4,
    "REMINDER_EMAIL_MINUTES": 24 * 60,
    "REMINDER_POPUP_MINUTES": 30
}

# Veritabanı Ayarları
DATABASE = {
    "DB_NAME": os.path.join(BASE_DIR, "vet_clinic.db")
}

# NLP Ayarları
NLP = {
    "ANIMAL_COLUMN_MAP": {
        "kedi": "price_for_cats",
        "köpek": "price_for_dogs",
        "kuş": "price_for_birds",
        "sürüngen": "price_for_reptilians",
        "kemirgen": "price_for_rodents",
        "egzotik": "price_for_exotic_animals"
    }
}