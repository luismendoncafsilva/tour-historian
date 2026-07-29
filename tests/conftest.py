import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

import pytest  # noqa: E402

from tour_historian.db import query_conn  # noqa: E402


@pytest.fixture(scope="session")
def conn():
    if not (ROOT / "data" / "tour.duckdb").exists():
        pytest.skip("DuckDB not built — run `make build` first")
    with query_conn() as c:
        yield c


def has_api_key() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))
