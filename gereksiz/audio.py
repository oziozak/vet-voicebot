import numpy as np
import pyaudio, wave, openai, os, subprocess
from dotenv import load_dotenv
from google.cloud import texttospeech
from config import AUDIO, OPENAI


load_dotenv()

openai_client = None
google_tts_client = None

try:
    openai_client =  openai.OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
    if os.getenv("GOOGLE_APPLICATION_CREDENTIALS"):
        google_tts_client = texttospeech.TextToSpeechClient()
    else:
        print("UYARI: Google Cloud kimlik bilgileri bulunamadı. TTS çalışmayabilir.")
except Exception as e:
    print(f"API istemcileri başlatılırken hata: {e}")

def record_audio(filename="recorded.wav"):
    print("🎙️ Kayıt başlatıldı (konuşmayı bitirince otomatik duracak)...")

    chunk = AUDIO["CHUNK"]
    rate = AUDIO["RATE"]
    channels = AUDIO["CHANNELS"]
    silence_threshold = AUDIO["SILENCE_THRESHOLD"]
    silence_duration = AUDIO["SILENCE_DURATION"]
    fmt = getattr(pyaudio, AUDIO["FORMAT"])

    p = pyaudio.PyAudio()
    stream = p.open(format=fmt,
                    channels=channels,
                    rate=rate,
                    input=True,
                    frames_per_buffer=chunk,)

    frames = []
    silent_chunks = 0
    silent_chunk_limit = int(rate / chunk * silence_duration)


    while True:
        data = stream.read(chunk)
        frames.append(data)
        audio_data = np.frombuffer(data, dtype=np.int16) #converts raw audio to 16 bit integers
        amplitude = np.abs(audio_data).mean() #avg loudness

        if amplitude < silence_threshold: #counts how long user has been quiet
            silent_chunks += 1
        else:
            silent_chunks = 0

        if silent_chunks > silent_chunk_limit: # stop speaking if silence has lasted longer than silent_chunk_limit
            break

    stream.stop_stream()
    stream.close()
    p.terminate()

    wf = wave.open(filename, "wb")
    wf.setnchannels(channels)
    wf.setsampwidth(p.get_sample_size(fmt))
    wf.setframerate(rate)
    wf.writeframes(b''.join(frames))
    wf.close()
    print("Recording saved to", filename)

def transcribe_audio(filename):
    print("🔊 Transcription started...")
    if not openai_client:
        print("HATA: OpenAI istemcisi başlatılmamış.")
        return ""

    try:
        with open(filename, "rb") as audio_file:
            transcript = openai_client.audio.transcriptions.create(
                model="whisper-1",
                file=audio_file,
                language="tr",
            )

        print("Transcript:", transcript.text)
        return transcript.text
    except Exception as e:
        print(f"Transkripsiyon hatası: {e}")
        return ""

def speak(text, output_filename= "response.mp3"):
    if not google_tts_client:
        print("HATA: Google TTS istemcisi başlatılmamış. Yanıt seslendirilemiyor.")
        return

    try:
        synthesis_input = texttospeech.SynthesisInput(text=text)

        voice = texttospeech.VoiceSelectionParams(
            language_code="tr-TR",
            name="tr-TR-Standard-B"
        )

        audio_config = texttospeech.AudioConfig(
            audio_encoding=texttospeech.AudioEncoding.MP3
        )

        response = google_tts_client.synthesize_speech(
            input=synthesis_input,
            voice=voice,
            audio_config=audio_config,
        )

        with open(output_filename, "wb") as out:
            out.write(response.audio_content)
            print(f"✅ Audio content written to {output_filename}")

        subprocess.call(["afplay", output_filename]) # play the audio

    except Exception as e:
        print(f"Metin seslendirme hatası: {e}")
