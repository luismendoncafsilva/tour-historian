"""Guard internals: statement unwrapping, function-name extraction, class lookup."""

import pytest
import sqlglot
from sqlglot import exp

from tour_historian.tools import sql as sqltool


def test_classes_ignores_names_absent_from_this_sqlglot():
    assert sqltool._classes("Select", "DefinitelyNotAnExpressionClass") == (exp.Select,)


def test_unwrap_strips_a_parenthesized_query():
    tree = sqlglot.parse_one("(SELECT 1)", read="duckdb")
    assert isinstance(sqltool._unwrap(tree), exp.Select)


def test_unwrap_returns_plain_statements_unchanged():
    tree = sqlglot.parse_one("SELECT 1", read="duckdb")
    assert sqltool._unwrap(tree) is tree


def test_func_names_includes_class_and_sql_name():
    fn = sqlglot.parse_one("SELECT count(*) FROM riders", read="duckdb").find(exp.Count)
    assert "count" in sqltool._func_names(fn)


def test_func_names_survives_a_function_without_a_sql_name():
    class _Broken(exp.Anonymous):
        def sql_name(self):
            raise RuntimeError("no name")

    fn = _Broken(this="weird_fn", expressions=[])
    assert sqltool._func_names(fn) == {"_broken", "weird_fn"}


def test_multiple_statements_are_rejected():
    with pytest.raises(sqltool.UnsafeSQL, match="exactly one statement"):
        sqltool.assert_safe_select("SELECT 1; SELECT 2")


def test_empty_sql_is_rejected():
    with pytest.raises(sqltool.UnsafeSQL):
        sqltool.assert_safe_select("")


def test_banned_function_name_is_rejected():
    with pytest.raises(sqltool.UnsafeSQL, match="function not permitted|table not permitted"):
        sqltool.assert_safe_select("SELECT read_json_auto('x.json')")
