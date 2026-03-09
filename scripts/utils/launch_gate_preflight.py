#!/usr/bin/env python3
"""Launch gate preflight checks for production readiness.

Usage:
  python scripts/utils/launch_gate_preflight.py
  python scripts/utils/launch_gate_preflight.py --require-production
  python scripts/utils/launch_gate_preflight.py --require-production --require-university
  python scripts/utils/launch_gate_preflight.py --env-file .env.production --require-production
"""

from __future__ import annotations

import argparse
import os
import sys
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


TRUE_VALUES = {"1", "true", "yes", "on"}


@dataclass
class CheckResult:
    name: str
    ok: bool
    severity: str  # "fail" | "warn"
    detail: str


def env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in TRUE_VALUES


def env_str(name: str) -> str:
    return os.getenv(name, "").strip()


def secret_key_value() -> str:
    return (os.getenv("SECRET_KEY") or os.getenv("SECRET") or "").strip()


def env_int(name: str) -> int | None:
    raw = env_str(name)
    if not raw:
        return None
    try:
        return int(raw)
    except ValueError:
        return None


def add_nonempty_check(results: list[CheckResult], name: str, severity: str = "fail") -> None:
    value = env_str(name)
    if value:
        results.append(CheckResult(name=name, ok=True, severity=severity, detail="set"))
    else:
        results.append(CheckResult(name=name, ok=False, severity=severity, detail="missing"))


def add_secret_key_check(results: list[CheckResult], severity: str = "fail") -> None:
    value = secret_key_value()
    if not value:
        results.append(CheckResult(name="SECRET_KEY", ok=False, severity=severity, detail="missing"))
        return
    if len(value) < 32:
        results.append(
            CheckResult(
                name="SECRET_KEY",
                ok=False,
                severity=severity,
                detail="must be at least 32 characters long",
            )
        )
        return
    results.append(CheckResult(name="SECRET_KEY", ok=True, severity=severity, detail="set (32+ chars)"))


def is_https_public_url(value: str) -> bool:
    return (
        bool(value)
        and value.startswith("https://")
        and "localhost" not in value
        and "127.0.0.1" not in value
    )


def add_file_check(
    results: list[CheckResult],
    env_name: str,
    project_root: Path,
    severity: str = "fail",
) -> None:
    value = env_str(env_name)
    if not value:
        results.append(CheckResult(name=env_name, ok=False, severity=severity, detail="missing"))
        return
    p = Path(value)
    if not p.is_absolute():
        p = project_root / p
    if p.exists():
        results.append(CheckResult(name=env_name, ok=True, severity=severity, detail=f"found: {p}"))
    else:
        results.append(CheckResult(name=env_name, ok=False, severity=severity, detail=f"not found: {p}"))


def run_checks(
    require_production: bool,
    require_university: bool,
    project_root: Path,
) -> tuple[list[CheckResult], bool]:
    results: list[CheckResult] = []

    app_env = env_str("APP_ENV").lower() or "development"
    is_production = app_env == "production"

    if require_production and not is_production:
        results.append(
            CheckResult(
                name="APP_ENV",
                ok=False,
                severity="fail",
                detail=f"expected 'production', got '{app_env}'",
            )
        )
    else:
        if is_production:
            results.append(CheckResult(name="APP_ENV", ok=True, severity="warn", detail="production"))
        else:
            results.append(
                CheckResult(
                    name="APP_ENV",
                    ok=False,
                    severity="warn",
                    detail=f"{app_env} (recommended: production for launch gate)",
                )
            )

    # Always check core secrets/providers.
    add_nonempty_check(results, "DATABASE_URL")
    db_url = env_str("DATABASE_URL")
    if db_url:
        results.append(
            CheckResult(
                name="DATABASE_URL scheme",
                ok=not db_url.startswith("sqlite"),
                severity="fail",
                detail="production database must not use sqlite",
            )
        )
        if is_production:
            results.append(
                CheckResult(
                    name="DATABASE_URL driver",
                    ok=db_url.startswith("postgresql+asyncpg://"),
                    severity="fail",
                    detail="expected postgresql+asyncpg URL",
                )
            )

    add_secret_key_check(results)
    add_nonempty_check(results, "OPENAI_API_KEY")
    add_file_check(results, "GOOGLE_APPLICATION_CREDENTIALS", project_root=project_root)
    add_nonempty_check(results, "VERIMOR_USERNAME")
    add_nonempty_check(results, "VERIMOR_PASSWORD")
    add_nonempty_check(results, "VERIMOR_HEADER")

    strict_tenant = env_bool("STRICT_TENANT_RESOLUTION", default=False)
    metrics_token = env_str("INTERNAL_METRICS_TOKEN")
    public_base = env_str("PUBLIC_BASE_URL")
    allowed_origins = env_str("ALLOWED_ORIGINS")
    allowed_hosts = env_str("ALLOWED_HOSTS")
    log_redact_pii = env_bool("LOG_REDACT_PII", default=True)
    university_enabled = env_bool("UNIVERSITY_FLOW_ENABLED", default=False)
    university_web_url = env_str("UNIVERSITY_WEB_URL")
    db_pool_size = env_int("DB_POOL_SIZE")
    db_max_overflow = env_int("DB_MAX_OVERFLOW")

    if is_production:
        results.append(
            CheckResult(
                name="STRICT_TENANT_RESOLUTION",
                ok=strict_tenant,
                severity="fail",
                detail="must be true in production",
            )
        )
        results.append(
            CheckResult(
                name="INTERNAL_METRICS_TOKEN",
                ok=bool(metrics_token),
                severity="fail",
                detail="required to protect /internal/metrics",
            )
        )

        public_ok = bool(public_base) and "localhost" not in public_base and "127.0.0.1" not in public_base
        results.append(
            CheckResult(
                name="PUBLIC_BASE_URL",
                ok=public_ok,
                severity="warn",
                detail=public_base or "missing",
            )
        )
        results.append(
            CheckResult(
                name="ALLOWED_ORIGINS",
                ok=bool(allowed_origins) and "localhost" not in allowed_origins,
                severity="fail",
                detail=allowed_origins or "missing",
            )
        )
        results.append(
            CheckResult(
                name="ALLOWED_HOSTS",
                ok=bool(allowed_hosts) and "localhost" not in allowed_hosts and "127.0.0.1" not in allowed_hosts,
                severity="fail",
                detail=allowed_hosts or "missing",
            )
        )
        results.append(
            CheckResult(
                name="LOG_REDACT_PII",
                ok=log_redact_pii,
                severity="fail",
                detail="must be true in production",
            )
        )
    else:
        results.append(
            CheckResult(
                name="STRICT_TENANT_RESOLUTION",
                ok=strict_tenant,
                severity="warn",
                detail=f"{strict_tenant} (recommended: true before production deploy)",
            )
        )
        results.append(
            CheckResult(
                name="INTERNAL_METRICS_TOKEN",
                ok=bool(metrics_token),
                severity="warn",
                detail="set" if metrics_token else "missing (ok for local dev)",
            )
        )

    if require_university and not university_enabled:
        results.append(
            CheckResult(
                name="UNIVERSITY_FLOW_ENABLED",
                ok=False,
                severity="fail",
                detail="expected true for university launch",
            )
        )

    if university_enabled or require_university:
        add_nonempty_check(results, "REBOOKING_SECRET")
        add_nonempty_check(results, "SUPABASE_URL")
        add_nonempty_check(results, "SUPABASE_SERVICE_KEY")
        results.append(
            CheckResult(
                name="UNIVERSITY_WEB_URL",
                ok=is_https_public_url(university_web_url),
                severity="fail" if is_production else "warn",
                detail=university_web_url or "missing",
            )
        )
        if is_production and db_pool_size is not None and db_max_overflow is not None:
            total_clients = db_pool_size + db_max_overflow
            results.append(
                CheckResult(
                    name="DB_POOL_SIZE + DB_MAX_OVERFLOW",
                    ok=total_clients <= 20,
                    severity="warn",
                    detail=f"{total_clients} total client connections configured",
                )
            )
    else:
        results.append(
            CheckResult(
                name="UNIVERSITY_FLOW_ENABLED",
                ok=False,
                severity="warn",
                detail="false (university production checks skipped)",
            )
        )

    has_fail = any((not r.ok) and r.severity == "fail" for r in results)
    return results, has_fail


def print_report(results: list[CheckResult]) -> None:
    print("Launch Gate Preflight")
    print("=" * 80)
    for r in results:
        if r.ok:
            status = "PASS"
        elif r.severity == "warn":
            status = "WARN"
        else:
            status = "FAIL"
        print(f"[{status}] {r.name}: {r.detail}")
    print("=" * 80)

    total = len(results)
    fail_count = sum(1 for r in results if (not r.ok) and r.severity == "fail")
    warn_count = sum(1 for r in results if (not r.ok) and r.severity == "warn")
    print(f"Summary: {total} checks, {fail_count} fail, {warn_count} warn")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run launch gate preflight checks.")
    parser.add_argument(
        "--env-file",
        default=".env",
        help="Path to env file to load before checks (default: .env)",
    )
    parser.add_argument(
        "--require-production",
        action="store_true",
        help="Fail if APP_ENV is not production.",
    )
    parser.add_argument(
        "--require-university",
        action="store_true",
        help="Fail if university launch requirements are not satisfied.",
    )
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parents[2]
    env_path = Path(args.env_file)
    if not env_path.is_absolute():
        env_path = project_root / env_path
    load_dotenv(dotenv_path=env_path, override=False)

    results, has_fail = run_checks(
        require_production=args.require_production,
        require_university=args.require_university,
        project_root=project_root,
    )
    print_report(results)
    return 1 if has_fail else 0


if __name__ == "__main__":
    sys.exit(main())
