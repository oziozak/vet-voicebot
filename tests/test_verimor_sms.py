from services import verimor_sms


class _FakeResponse:
    status_code = 200

    @staticmethod
    def json():
        return {"ok": True}


class _FakeClient:
    def __init__(self, recorder: dict):
        self._recorder = recorder

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def post(self, url, json):
        self._recorder["url"] = url
        self._recorder["json"] = json
        return _FakeResponse()


def test_verimor_sms_uses_turkish_datacoding(monkeypatch):
    recorded = {}

    monkeypatch.setenv("VERIMOR_USERNAME", "user")
    monkeypatch.setenv("VERIMOR_PASSWORD", "pass")
    monkeypatch.setenv("VERIMOR_HEADER", "HEADER")
    monkeypatch.setattr(verimor_sms.httpx, "Client", lambda timeout=10.0: _FakeClient(recorded))

    result = verimor_sms.send_sms_result("+90 555 123 45 67", "Randevunuz onaylandı, görüşürüz.")

    assert result["success"] is True
    assert result["accepted"] is True
    assert recorded["json"]["datacoding"] == 1
    assert recorded["json"]["messages"][0]["msg"] == "Randevunuz onaylandı, görüşürüz."
    assert recorded["json"]["messages"][0]["dest"] == "905551234567"


def test_verimor_sms_keeps_default_datacoding_for_ascii(monkeypatch):
    recorded = {}

    monkeypatch.setenv("VERIMOR_USERNAME", "user")
    monkeypatch.setenv("VERIMOR_PASSWORD", "pass")
    monkeypatch.setenv("VERIMOR_HEADER", "HEADER")
    monkeypatch.setattr(verimor_sms.httpx, "Client", lambda timeout=10.0: _FakeClient(recorded))

    result = verimor_sms.send_sms_result("+90 555 123 45 67", "Test message")

    assert result["success"] is True
    assert recorded["json"]["datacoding"] == 0


def test_verimor_sms_warns_for_long_turkish_multisegment_message(monkeypatch, caplog):
    recorded = {}

    monkeypatch.setenv("VERIMOR_USERNAME", "user")
    monkeypatch.setenv("VERIMOR_PASSWORD", "pass")
    monkeypatch.setenv("VERIMOR_HEADER", "HEADER")
    monkeypatch.setattr(verimor_sms.httpx, "Client", lambda timeout=10.0: _FakeClient(recorded))

    long_message = "ğ" * 71
    with caplog.at_level("WARNING"):
        result = verimor_sms.send_sms_result("+90 555 123 45 67", long_message)

    assert result["success"] is True
    assert recorded["json"]["datacoding"] == 1
    assert "multi-part UCS-2 SMS" in caplog.text


def test_verimor_sms_captures_http_error_details(monkeypatch):
    class _FailResponse:
        status_code = 401
        text = "Geçersiz kullanıcı adı/şifre"

    class _FailClient:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb):
            return False

        def post(self, url, json):
            return _FailResponse()

    monkeypatch.setenv("VERIMOR_USERNAME", "user")
    monkeypatch.setenv("VERIMOR_PASSWORD", "pass")
    monkeypatch.setenv("VERIMOR_HEADER", "HEADER")
    monkeypatch.setattr(verimor_sms.httpx, "Client", lambda timeout=10.0: _FailClient())

    result = verimor_sms.send_sms_result("+90 555 123 45 67", "Test message")

    assert result["success"] is False
    assert result["accepted"] is False
    assert result["http_status"] == 401
    assert "Geçersiz kullanıcı adı/şifre" in result["error_message"]
