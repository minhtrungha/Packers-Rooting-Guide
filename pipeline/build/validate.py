"""JSON Schema validation: the deploy gate, importable and runnable as a CLI.

    python -m pipeline.build.validate data/latest.json _site/data/version.json
"""

from __future__ import annotations

import json
import sys
from functools import cache
from pathlib import Path

from jsonschema import Draft202012Validator

SCHEMA_DIR = Path(__file__).resolve().parents[2] / "schemas"


@cache
def _validator(name: str) -> Draft202012Validator:
    schema = json.loads((SCHEMA_DIR / name).read_text("utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _check(doc: object, name: str) -> None:
    errors = sorted(_validator(name).iter_errors(doc), key=lambda e: list(e.absolute_path))
    if errors:
        lines = [f"{'/'.join(map(str, e.absolute_path)) or '<root>'}: {e.message}" for e in errors[:20]]
        raise ValueError(f"{name}: {len(errors)} schema error(s)\n" + "\n".join(lines))


def validate_payload(doc: object) -> None:
    _check(doc, "payload.schema.json")


def validate_version(doc: object) -> None:
    _check(doc, "version.schema.json")


def main(argv: list[str]) -> int:
    status = 0
    for arg in argv:
        doc = json.loads(Path(arg).read_text("utf-8"))
        try:
            if Path(arg).name == "version.json":
                validate_version(doc)
            else:
                validate_payload(doc)
            print(f"{arg}: valid")
        except ValueError as exc:
            print(exc)
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
