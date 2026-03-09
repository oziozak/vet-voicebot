from pathlib import Path

from scripts.utils import launch_gate_preflight


def _base_env() -> dict[str, str]:
    return {
        "APP_ENV": "production",
        "DATABASE_URL": "postgresql+asyncpg://user:pass@db.example.com:5432/app",
        "SECRET_KEY": "x" * 40,
        "OPENAI_API_KEY": "sk-test",
        "GOOGLE_APPLICATION_CREDENTIALS": "tests/fixtures/gcloud.json",
        "VERIMOR_USERNAME": "user",
        "VERIMOR_PASSWORD": "pass",
        "VERIMOR_HEADER": "VIONERA",
        "STRICT_TENANT_RESOLUTION": "true",
        "INTERNAL_METRICS_TOKEN": "metrics-token",
        "PUBLIC_BASE_URL": "https://api.example.com",
        "ALLOWED_ORIGINS": "https://api.example.com,https://app.example.com",
        "ALLOWED_HOSTS": "api.example.com,app.example.com",
        "LOG_REDACT_PII": "1",
    }


def test_launch_gate_preflight_requires_university_prod_fields(monkeypatch, tmp_path):
    creds = tmp_path / "gcloud.json"
    creds.write_text("{}", encoding="utf-8")

    for key in (
        "REBOOKING_SECRET",
        "SUPABASE_URL",
        "SUPABASE_SERVICE_KEY",
        "UNIVERSITY_WEB_URL",
    ):
        monkeypatch.delenv(key, raising=False)

    env = _base_env()
    env["GOOGLE_APPLICATION_CREDENTIALS"] = str(creds)
    env["UNIVERSITY_FLOW_ENABLED"] = "true"

    for key, value in env.items():
        monkeypatch.setenv(key, value)

    results, has_fail = launch_gate_preflight.run_checks(
        require_production=True,
        require_university=True,
        project_root=Path.cwd(),
    )

    assert has_fail is True
    failing_names = {r.name for r in results if (not r.ok) and r.severity == "fail"}
    assert "REBOOKING_SECRET" in failing_names
    assert "SUPABASE_URL" in failing_names
    assert "SUPABASE_SERVICE_KEY" in failing_names
    assert "UNIVERSITY_WEB_URL" in failing_names


def test_launch_gate_preflight_passes_university_prod_fields(monkeypatch, tmp_path):
    creds = tmp_path / "gcloud.json"
    creds.write_text("{}", encoding="utf-8")

    env = _base_env()
    env.update(
        {
            "GOOGLE_APPLICATION_CREDENTIALS": str(creds),
            "UNIVERSITY_FLOW_ENABLED": "true",
            "REBOOKING_SECRET": "rebooking-secret",
            "SUPABASE_URL": "https://example.supabase.co",
            "SUPABASE_SERVICE_KEY": "service-key",
            "UNIVERSITY_WEB_URL": "https://university.example.com",
            "DB_POOL_SIZE": "5",
            "DB_MAX_OVERFLOW": "5",
        }
    )

    for key, value in env.items():
        monkeypatch.setenv(key, value)

    results, has_fail = launch_gate_preflight.run_checks(
        require_production=True,
        require_university=True,
        project_root=Path.cwd(),
    )

    assert has_fail is False
    result_map = {r.name: r for r in results}
    assert result_map["DATABASE_URL driver"].ok is True
    assert result_map["UNIVERSITY_WEB_URL"].ok is True
    assert result_map["DB_POOL_SIZE + DB_MAX_OVERFLOW"].ok is True


def test_launch_gate_preflight_rejects_short_secret_key(monkeypatch, tmp_path):
    creds = tmp_path / "gcloud.json"
    creds.write_text("{}", encoding="utf-8")

    env = _base_env()
    env["GOOGLE_APPLICATION_CREDENTIALS"] = str(creds)
    env["SECRET_KEY"] = "too-short-secret"

    for key, value in env.items():
        monkeypatch.setenv(key, value)

    results, has_fail = launch_gate_preflight.run_checks(
        require_production=True,
        require_university=False,
        project_root=Path.cwd(),
    )

    assert has_fail is True
    result_map = {r.name: r for r in results}
    assert result_map["SECRET_KEY"].ok is False
    assert "32 characters" in result_map["SECRET_KEY"].detail


def test_launch_gate_preflight_rejects_non_https_university_web_url(monkeypatch, tmp_path):
    creds = tmp_path / "gcloud.json"
    creds.write_text("{}", encoding="utf-8")

    env = _base_env()
    env.update(
        {
            "GOOGLE_APPLICATION_CREDENTIALS": str(creds),
            "UNIVERSITY_FLOW_ENABLED": "true",
            "REBOOKING_SECRET": "rebooking-secret",
            "SUPABASE_URL": "https://example.supabase.co",
            "SUPABASE_SERVICE_KEY": "service-key",
            "UNIVERSITY_WEB_URL": "http://university.example.com",
        }
    )

    for key, value in env.items():
        monkeypatch.setenv(key, value)

    results, has_fail = launch_gate_preflight.run_checks(
        require_production=True,
        require_university=True,
        project_root=Path.cwd(),
    )

    assert has_fail is True
    result_map = {r.name: r for r in results}
    assert result_map["UNIVERSITY_WEB_URL"].ok is False


def test_launch_gate_preflight_fails_when_university_launch_is_required(monkeypatch, tmp_path):
    creds = tmp_path / "gcloud.json"
    creds.write_text("{}", encoding="utf-8")

    env = _base_env()
    env["GOOGLE_APPLICATION_CREDENTIALS"] = str(creds)
    env["UNIVERSITY_FLOW_ENABLED"] = "false"

    for key, value in env.items():
        monkeypatch.setenv(key, value)

    results, has_fail = launch_gate_preflight.run_checks(
        require_production=True,
        require_university=True,
        project_root=Path.cwd(),
    )

    assert has_fail is True
    result_map = {r.name: r for r in results}
    assert result_map["UNIVERSITY_FLOW_ENABLED"].ok is False
