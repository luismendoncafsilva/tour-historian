"""Guard allowlist: legit query shapes accepted, exploits rejected at parse time."""

import pytest

from tour_historian.tools.sql import UnsafeSQL, assert_safe_select

ACCEPTED = [
    "SELECT rider FROM riders WHERE year = 1989",
    "SELECT rider FROM riders UNION SELECT winner FROM stages",          # UNION root
    "(SELECT count(*) FROM stages)",                                     # parenthesized
    "WITH w AS (SELECT * FROM riders) SELECT rider FROM w",              # CTE alias
    "SELECT year FROM riders INTERSECT SELECT year FROM stages",
]

REJECTED = [
    "SELECT * FROM read_csv('/etc/passwd')",          # typed ReadCSV -> table allowlist
    "SELECT * FROM read_parquet('x.pq')",
    "SELECT * FROM glob('*.csv')",
    "WITH e AS (SELECT * FROM read_csv('/etc/passwd')) SELECT * FROM e",  # CTE-hidden read
    "SELECT * FROM main.riders",                      # qualified name
    "SELECT * FROM secrets",                          # non-allowlisted table
    "PRAGMA database_list",
    "SET memory_limit = '1GB'",
    "ATTACH 'x.db' AS y",
    "DELETE FROM riders",
    "DROP TABLE riders",
]


@pytest.mark.parametrize("sql", ACCEPTED)
def test_accepted(sql):
    assert_safe_select(sql)  # must not raise


@pytest.mark.parametrize("sql", REJECTED)
def test_rejected(sql):
    with pytest.raises(UnsafeSQL):
        assert_safe_select(sql)
