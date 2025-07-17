# Audio recording settings
AUDIO = {
    "CHUNK": 1024,              # buffer size
    "FORMAT": "paInt16",      # pyaudio format
    "CHANNELS": 1,              # mono audio
    "RATE": 44100,              # sample rate
    "SILENCE_THRESHOLD": 1500,  # amplitude threshold to detect silence
    "SILENCE_DURATION": 3       # seconds of silence before stop
}

# OpenAI model settings
OPENAI = {
    "MODEL": "gpt-3.5-turbo",
    "MAX_TOKENS": 100,
    #"TIMEOUT": 30              # seconds for API call timeout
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
    "REMINDER_EMAIL_MINUTES": 24 * 60,
    "REMINDER_POPUP_MINUTES": 30
}