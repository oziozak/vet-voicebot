#!/usr/bin/env python3
"""Staging environment preflight checks.

Usage:
  python scripts/utils/staging_preflight.py
  python scripts/utils/staging_preflight.py --env-file .env.staging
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


def add_nonempty(results: list[CheckResult], name: str, severity: str = "fail") -> None:
    value = env_str(name)
    results.append(
        CheckResult(
            name=name,
            ok=bool(value),
            severity=severity,
            detail="set" if value else "missing",
        )
    )


def run_checks() -> tuple[list[CheckResult], bool]:
    results: list[CheckResult] = []

    app_env = env_str("APP_ENV").lower()
    results.append(
        CheckResult(
            name="APP_ENV",
            ok=app_env == "staging",
            severity="fail",
            detail=f"expected 'staging', got '{app_env or 'missing'}'",
        )
    )

    db_url = env_str("DATABASE_URL")
    db_ok = db_url.startswith("postgresql+asyncpg://")
    results.append(
        CheckResult(
            name="DATABASE_URL",
            ok=db_ok,
            severity="fail",
            detail="postgresql+asyncpg URL required for staging Supabase",
        )
    )
    if db_url:
        results.append(
            CheckResult(
                name="DATABASE_URL host",
                ok=("supabase.co" in db_url) or ("supabase.com" in db_url),
                severity="warn",
                detail="expected Supabase host in staging",
            )
        )

    add_nonempty(results, "SECRET_KEY")
    add_nonempty(results, "OPENAI_API_KEY")
    add_nonempty(results, "PUBLIC_BASE_URL")
    add_nonempty(results, "ALLOWED_ORIGINS")
    add_nonempty(results, "ALLOWED_HOSTS")
    add_nonempty(results, "INTERNAL_METRICS_TOKEN", severity="warn")

    strict_tenant = env_bool("STRICT_TENANT_RESOLUTION", default=False)
    results.append(
        CheckResult(
            name="STRICT_TENANT_RESOLUTION",
            ok=strict_tenant,
            severity="warn",
            detail="recommended true in staging",
        )
    )

    if env_bool("UNIVERSITY_FLOW_ENABLED", default=False):
        add_nonempty(results, "REBOOKING_SECRET")
        add_nonempty(results, "UNIVERSITY_WEB_URL")
        add_nonempty(results, "SUPABASE_URL")
        add_nonempty(results, "SUPABASE_SERVICE_KEY")
    else:
        results.append(
            CheckResult(
                name="UNIVERSITY_FLOW_ENABLED",
                ok=False,
                severity="warn",
                detail="false (university staging tests will be skipped)",
            )
        )

    has_fail = any((not r.ok) and r.severity == "fail" for r in results)
    return results, has_fail


def print_report(results: list[CheckResult]) -> None:
    print("Staging Preflight")
    print("=" * 72)
    for r in results:
        if r.ok:
            status = "PASS"
        elif r.severity == "warn":
            status = "WARN"
        else:
            status = "FAIL"
        print(f"[{status}] {r.name}: {r.detail}")
    print("=" * 72)
    fail_count = sum(1 for r in results if (not r.ok) and r.severity == "fail")
    warn_count = sum(1 for r in results if (not r.ok) and r.severity == "warn")
    print(f"Summary: {len(results)} checks, {fail_count} fail, {warn_count} warn")


def main() -> int:
    parser = argparse.ArgumentParser(description="Run staging env preflight checks.")
    parser.add_argument(
        "--env-file",
        default=".env.staging",
        help="Path to env file to load before checks (default: .env.staging)",
    )
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parents[2]
    env_path = Path(args.env_file)
    if not env_path.is_absolute():
        env_path = project_root / env_path
    load_dotenv(dotenv_path=env_path, override=False)

    results, has_fail = run_checks()
    print_report(results)
    return 1 if has_fail else 0


if __name__ == "__main__":
    sys.exit(main())
