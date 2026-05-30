from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Mapping


REPORT_VERSION = "operator-smoke-secret-presence-v1"

REQUIRED_ENV_VARS = [
    "OTDZEN_OPERATOR_SMOKE_BASE_URL",
    "OTDZEN_OPERATOR_SMOKE_INTERNAL_KEY",
    "OTDZEN_OPERATOR_SMOKE_EMAIL",
]

TARGET_SECRET_NAMES = {
    "production": {
        "OTDZEN_OPERATOR_SMOKE_BASE_URL": "OTDZEN_OPERATOR_SMOKE_PRODUCTION_BASE_URL",
        "OTDZEN_OPERATOR_SMOKE_INTERNAL_KEY": "OTDZEN_OPERATOR_SMOKE_PRODUCTION_INTERNAL_KEY",
        "OTDZEN_OPERATOR_SMOKE_EMAIL": "OTDZEN_OPERATOR_SMOKE_PRODUCTION_EMAIL",
    },
    "staging": {
        "OTDZEN_OPERATOR_SMOKE_BASE_URL": "OTDZEN_OPERATOR_SMOKE_STAGING_BASE_URL",
        "OTDZEN_OPERATOR_SMOKE_INTERNAL_KEY": "OTDZEN_OPERATOR_SMOKE_STAGING_INTERNAL_KEY",
        "OTDZEN_OPERATOR_SMOKE_EMAIL": "OTDZEN_OPERATOR_SMOKE_STAGING_EMAIL",
    },
}


@dataclass(frozen=True)
class SecretPresence:
    env_name: str
    secret_name: str
    present: bool


def _present(value: str | None) -> bool:
    return bool((value or "").strip())


def build_secret_presence_report(
    *,
    target: str,
    env: Mapping[str, str | None] | None = None,
) -> dict[str, object]:
    env_map = env or os.environ
    target_key = target.lower()
    target_names = TARGET_SECRET_NAMES.get(target_key, {})
    required = [
        SecretPresence(
            env_name=name,
            secret_name=target_names.get(name, name),
            present=_present(env_map.get(name)),
        )
        for name in REQUIRED_ENV_VARS
    ]
    missing = [item.secret_name for item in required if not item.present]
    return {
        "report_version": REPORT_VERSION,
        "target": target_key,
        "passed": len(missing) == 0,
        "protected_credentials_present": len(missing) == 0,
        "redacted": True,
        "required": [asdict(item) for item in required],
        "missing_secret_names": missing,
        "setup_commands": [
            f"gh secret set {secret_name} --body <redacted>"
            for secret_name in target_names.values()
        ],
    }


def _write_json(path: Path, payload: dict[str, object]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(payload, handle, indent=2, sort_keys=True)
        handle.write("\n")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Check operator smoke secret presence without printing secret values.")
    parser.add_argument("--target", choices=sorted(TARGET_SECRET_NAMES), default="production")
    parser.add_argument("--output", default=None, help="Optional path to write the JSON report.")
    parser.add_argument("--compact", action="store_true", help="Print compact JSON to stdout.")
    parser.add_argument("--fail-on-missing", action="store_true", help="Return exit code 1 when required secrets are missing.")
    return parser


def main() -> int:
    args = _build_parser().parse_args()
    report = build_secret_presence_report(target=args.target)
    if args.output:
        _write_json(Path(args.output), report)
    print(json.dumps(report, indent=None if args.compact else 2, sort_keys=True))
    if args.fail_on_missing and not report["passed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
