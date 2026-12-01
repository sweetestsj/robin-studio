"""Static checks that the DB init SQL is idempotent and complete (no DB needed)."""
import re
from pathlib import Path

SQL = (Path(__file__).resolve().parent.parent / "db" / "init.sql").read_text()


def test_never_drops_tables():
    assert not re.search(r"\bDROP\s+TABLE\b", SQL, re.I)


def test_all_creates_are_if_not_exists():
    for m in re.finditer(r"CREATE\s+(TABLE|EXTENSION|INDEX)\s+(?!IF NOT EXISTS)", SQL, re.I):
        raise AssertionError(m.group(0))
    assert "CREATE EXTENSION IF NOT EXISTS vector" in SQL


def test_all_alters_add_column_if_not_exists():
    for stmt in re.findall(r"ALTER\s+TABLE[^;]*;", SQL, re.I):
        assert "ADD COLUMN IF NOT EXISTS" in stmt.upper(), stmt


def test_expected_tables_and_columns():
    for t in ("vault_assets", "ignored_hashes", "sessions", "session_versions"):
        assert re.search(rf"CREATE TABLE IF NOT EXISTS {t}\b", SQL), t
    for col in ("source_type", "tags", "embedding", "vector(", "phash"):
        assert col in SQL, col


def test_default_literals_are_valid_sql():
    """DEFAULT must be a number, function call, NULL/boolean, or quoted literal.

    Regression: bare DEFAULT photo / DEFAULT []::jsonb are invalid Postgres.
    """
    ok = re.compile(
        r"^(\x27[^\x27]*\x27(::\w+)?|-?\d+(\.\d+)?|NULL|TRUE|FALSE|\w+\(\)(::\w+)?)$", re.I
    )
    defaults = re.findall(r"\bDEFAULT\s+(.+?)\s*(?:,|;|\n|$)", SQL, re.I)
    assert defaults
    for d in defaults:
        assert ok.match(d.strip()), f"invalid DEFAULT literal: {d}"
