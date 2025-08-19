# tests/test_twiml_flow.py
import pytest
from fastapi.testclient import TestClient

from app import app, cache_set_speech
from settings import settings

client = TestClient(app)


def _assert_xml_has(text: str, needle: str):
    assert needle in text, (
        f"XML beklenen içeriği taşımıyor:\n"
        f"  aranan: {needle}\n"
        f"  xml: {text}"
    )


def test_handle_speech_stage1_fast_reply_and_redirect():
    # Twilio signature doğrulamasını kapat (testte gerekli)
    settings.TWILIO_VERIFY_SIGNATURE = False

    r = client.post(
        "/handle-speech",
        data={
            "From": "+905551112233",
            "CallSid": "CA_TEST_1",
            "SpeechResult": "yarın öğleden sonra üçte aşı",
        },
    )
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/xml")
    xml = r.text

    # Hızlı yanıt (Say) geldi mi?
    _assert_xml_has(xml, "<Say")
    _assert_xml_has(xml, "Bir saniye")          # metni gevşek kontrol et
    _assert_xml_has(xml, "</Say>")

    # Redirect stage2'ye gidiyor mu ve state taşınıyor mu?
    _assert_xml_has(xml, "<Redirect")
    _assert_xml_has(xml, "handle-speech-stage2")
    _assert_xml_has(xml, "caller_phone=+905551112233")
    _assert_xml_has(xml, "call_sid=CA_TEST_1")


def test_handle_speech_stage2_runs_agent_and_gathers_again(monkeypatch):
    settings.TWILIO_VERIFY_SIGNATURE = False

    # Stage2, konuşmayı cache’ten okuyor; test için önceden dolduralım.
    cache_set_speech("CA_TEST_2", "yarın kontrol randevusu")

    # Ajanı sahtele: hızlı ve deterministik cevap döndürsün.
    async def fake_run(user_input: str, user_context: str = ""):
        return {"output": "Randevunuzu hangi evcil hayvanınız için almak istiyorsunuz?"}

    import app as app_module
    monkeypatch.setattr(app_module.agent, "run", fake_run, raising=True)

    r = client.post(
        "/handle-speech-stage2?caller_phone=+905551112233&call_sid=CA_TEST_2",
        data={"From": "+905551112233"},
    )
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/xml")
    xml = r.text

    # Ajan cevabı söylendi mi?
    _assert_xml_has(xml, "Randevunuzu hangi evcil hayvanınız için almak istiyorsunuz?")

    # Bir sonraki tur için yeniden Gather açıldı mı ve caller taşındı mı?
    _assert_xml_has(xml, "<Gather")
    _assert_xml_has(xml, 'input="speech"')
    _assert_xml_has(xml, "action=\"/handle-speech?caller_phone=+905551112233\"")
