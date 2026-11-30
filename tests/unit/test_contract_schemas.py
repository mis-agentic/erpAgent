"""Published contracts in docs/schemas must match the code that serves them."""

import pytest

from scripts.export_openapi import SCHEMA_DIR, build_schemas, render

SCHEMAS = build_schemas()


@pytest.mark.parametrize("name", sorted(SCHEMAS))
def test_published_schema_is_current(name: str) -> None:
    path = SCHEMA_DIR / name
    assert path.exists(), f"{name} is missing; run `uv run python scripts/export_openapi.py`"
    assert path.read_text(encoding="utf-8") == render(SCHEMAS[name]), (
        f"{name} is out of date; run `uv run python scripts/export_openapi.py`"
    )


def test_every_published_schema_is_generated() -> None:
    assert {path.name for path in SCHEMA_DIR.glob("*.json")} == set(SCHEMAS)
