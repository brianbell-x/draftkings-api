"""The local OpenAPI contract is validated without network requests or output files."""

import json
from pathlib import Path

from jsonschema import Draft202012Validator
from openapi_spec_validator import validate_spec

ROOT = Path(__file__).resolve().parents[1]


def load_contract():
    return json.loads((ROOT / "reference/openapi.json").read_text(encoding="utf-8"))


def validate_contract(spec):
    validate_spec(spec)
    for path, item in spec["paths"].items():
        if set(item) != {"get"}:
            raise ValueError(f"Only GET operations are supported: {path}")
    for schema in spec["components"]["schemas"].values():
        Draft202012Validator.check_schema(schema)


def main():
    spec = load_contract()
    validate_contract(spec)
    print(f"PASS: {len(spec['paths'])} read operations and {len(spec['components']['schemas'])} schemas validated offline.")


if __name__ == "__main__":
    main()
