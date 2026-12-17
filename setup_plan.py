"""Compare a Linux setup profile with a synthetic snapshot. Never modify hosts."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

NAME = re.compile(r"[a-z0-9][a-z0-9_.+-]{0,63}")
PATH = re.compile(r"/(?:[a-z0-9][a-z0-9_.-]{0,63}/)*[a-z0-9][a-z0-9_.-]{0,63}")
MODE = re.compile(r"0[0-7]{3}")
SECTIONS = {"packages", "services", "directories"}


def without_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key!r}")
        result[key] = value
    return result


def load_state(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as source:
        data = json.load(source, object_pairs_hook=without_duplicates)
    if not isinstance(data, dict) or set(data) != SECTIONS:
        raise ValueError(f"{path.name}: expected exactly packages, services, directories")
    packages, services, directories = (data[key] for key in ("packages", "services", "directories"))
    if not isinstance(packages, list) or any(
        not isinstance(item, str) or not NAME.fullmatch(item) for item in packages
    ):
        raise ValueError(f"{path.name}: packages must be a list of simple package names")
    if len(set(packages)) != len(packages):
        raise ValueError(f"{path.name}: duplicate package names")
    if not isinstance(services, dict):
        raise ValueError(f"{path.name}: services must be an object")
    for name, status in services.items():
        if not NAME.fullmatch(name) or not isinstance(status, dict) or (
            set(status) != {"enabled", "running"} or
            any(type(value) is not bool for value in status.values())
        ):
            raise ValueError(f"{path.name}: service {name!r} requires boolean enabled and running")
    if not isinstance(directories, dict):
        raise ValueError(f"{path.name}: directories must be an object")
    for target, mode in directories.items():
        if not PATH.fullmatch(target) or not isinstance(mode, str) or not MODE.fullmatch(mode):
            raise ValueError(f"{path.name}: directory {target!r} needs a canonical path and mode like 0750")
    return data


def compare(profile: dict[str, Any], snapshot: dict[str, Any]) -> list[dict[str, Any]]:
    checks = []

    def record(kind: str, name: str, field: str, expected: Any, actual: Any) -> None:
        checks.append(dict(kind=kind, name=name, field=field, expected=expected,
                           observed=actual, compliant=actual == expected))

    for name in sorted(profile["packages"]):
        record("package", name, "installed", True, name in snapshot["packages"])
    for name, desired in sorted(profile["services"].items()):
        current = snapshot["services"].get(name, {})
        for field in ("enabled", "running"):
            record("service", name, field, desired[field], current.get(field))
    for name, mode in sorted(profile["directories"].items()):
        record("directory", name, "mode", mode, snapshot["directories"].get(name))
    return checks


def playbook(checks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    # JSON is accepted as a playbook format by Ansible. Only trusted fixed
    # expressions and validated literal names are embedded; no Jinja input.
    audit_items = [
        {"label": f"{row['kind']} {row['name']} / {row['field']}",
         "expected": row["expected"], "observed": row["observed"],
         "compliant": row["compliant"]}
        for row in checks
    ]
    return [{
        "name": "Check synthetic Linux setup facts",
        "hosts": "localhost",
        "connection": "local",
        "gather_facts": False,
        "become": False,
        "tasks": [{
            "name": "Assert each setup requirement against the saved snapshot",
            "ansible.builtin.assert": {
                "that": ["setup_item.compliant"],
                "fail_msg": "{{ setup_item.label }}: expected {{ setup_item.expected | to_json }}, observed {{ setup_item.observed | to_json }}",
                "success_msg": "{{ setup_item.label }} matches"
            },
            "loop": audit_items,
            "loop_control": {"loop_var": "setup_item", "label": "{{ setup_item.label }}"}
        }]
    }]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile", type=Path)
    parser.add_argument("snapshot", type=Path)
    parser.add_argument("--format", choices=("plan", "playbook"), default="plan")
    parser.add_argument("--check", action="store_true", help="exit 1 if requirements do not match")
    args = parser.parse_args()
    try:
        profile, snapshot = load_state(args.profile), load_state(args.snapshot)
        if not any(profile.values()):
            raise ValueError("profile must contain at least one requirement")
        checks = compare(profile, snapshot)
    except (OSError, ValueError) as exc:
        print(f"input error: {exc}", file=sys.stderr)
        return 2
    changes = sum(not row["compliant"] for row in checks)
    output = playbook(checks) if args.format == "playbook" else {
        "changes_needed": changes, "checks": checks
    }
    print(json.dumps(output, indent=2, ensure_ascii=False))
    return 1 if args.check and changes else 0


if __name__ == "__main__":
    raise SystemExit(main())
