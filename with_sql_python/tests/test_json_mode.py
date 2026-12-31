# -*- coding: utf-8 -*-
"""JSON_TABLE 模式測試：把產出的 SQL 反向解析，確認資料與原始資料完全一致。"""
import json
import os
import re
import sys
from datetime import datetime
from decimal import Decimal

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import json_table as jt  # noqa: E402
from core.models import ColumnSpec, Options, TableSpec  # noqa: E402
from core.sql_builder import decide_mode, generate_all  # noqa: E402


def mk(rows, cols, name="T"):
    return TableSpec(name, "S", [ColumnSpec(n, t) for n, t in cols],
                     raw_rows=[(i + 1, list(r)) for i, r in enumerate(rows)])


def opts(**kw):
    kw.setdefault("header_row", False)
    kw.setdefault("output_mode", "json")
    return Options(**kw)


_JT = re.compile(r"JSON_TABLE\(\n(.*?),\n\s*'\$\[\*\]'", re.S)


def literals(sql):
    """每個 JSON_TABLE 區塊的所有字串常值（已確認不含單引號）。"""
    out = []
    for m in _JT.finditer(sql):
        out.append(re.findall(r"'([^']*)'", m.group(1)))
    return out


def reassemble(sql):
    """模擬 Oracle：串接所有片段後以 JSON 解析，回傳全部列。"""
    rows = []
    for lits in literals(sql):
        rows.extend(json.loads("".join(lits), parse_float=Decimal, parse_int=Decimal))
    return rows


def test_roundtrip_special_characters():
    data = [["T'1", "a&b", 1, "中文\n換行\"引號\\反斜線"],
            ["", None, None, None],
            ["x" * 50, "<tag>;--/*", Decimal("0.0000001"), "😀"]]
    t = mk(data, [("A", "TEXT"), ("B", "TEXT"), ("N", "NUMBER"), ("C", "TEXT")])
    res = generate_all([t], opts(encoding="utf-8"))
    assert res.ok_tables == ["T"], res.issues
    sql = res.merged
    assert "&" not in sql                      # 不會觸發 SQL Developer 替代變數
    rows = reassemble(sql)
    assert rows[0][0] == "T'1" and rows[0][1] == "a&b" and rows[0][3] == "中文\n換行\"引號\\反斜線"
    assert rows[1] == [None, None, None, None]
    assert rows[2][2] == Decimal("0.0000001")
    assert rows[2][3] == "😀"


def test_literal_limits_and_no_quotes_or_newlines():
    data = [[f"客戶'{i}&" * 3, i * 1.5] for i in range(300)]
    t = mk(data, [("A", "TEXT"), ("N", "NUMBER")])
    res = generate_all([t], opts(chunk_bytes=700, rows_per_block=50, encoding="utf-8"))
    lits = [x for blk in literals(res.merged) for x in blk]
    assert lits
    for x in lits:
        assert jt.byte_len(x) <= 700
        assert "\n" not in x and "'" not in x and "&" not in x
    assert len(reassemble(res.merged)) == 300


def test_oversize_single_row_is_split_and_reassembled():
    big = "長" * 1000 + "'&" * 200
    t = mk([["a", 1], [big, 2], ["z", 3]], [("A", "TEXT"), ("N", "NUMBER")])
    res = generate_all([t], opts(chunk_bytes=500, encoding="utf-8"))
    assert res.ok_tables == ["T"], res.issues
    for x in [x for blk in literals(res.merged) for x in blk]:
        assert jt.byte_len(x) <= 500
    assert reassemble(res.merged)[1][0] == big


def test_blocks_union_all_and_outer_select():
    t = mk([[f"v{i}", i] for i in range(25)], [("A", "TEXT"), ("N", "NUMBER")])
    res = generate_all([t], opts(rows_per_block=10))
    sql = res.merged
    assert sql.count("JSON_TABLE(") == 3 and sql.count("UNION ALL") == 2
    assert "SELECT A, N\n  FROM (" in sql
    assert len(reassemble(sql)) == 25
    assert res.table_stats["T"].blocks == 3


def test_single_block_simple_form_and_options():
    t = mk([["a", 1], ["b", 2]], [("A", "TEXT"), ("N", "NUMBER")])
    sql = generate_all([t], opts()).merged
    assert sql.startswith("WITH T AS (\n  SELECT * FROM JSON_TABLE(")
    assert "A VARCHAR2(" in sql and "N NUMBER PATH '$[1]' ERROR ON ERROR" in sql
    assert "'$[*]' ERROR ON ERROR" in sql
    sql2 = generate_all([t], opts(json_error_on_error=False, materialize=True)).merged
    assert "ERROR ON ERROR" not in sql2 and "/*+ MATERIALIZE */" in sql2


def test_varchar_width_covers_data_and_too_long_is_error():
    t = mk([["中" * 10, 1], ["ab", 2]], [("A", "TEXT"), ("N", "NUMBER")])
    sql = generate_all([t], opts()).merged
    width = int(re.search(r"A VARCHAR2\((\d+)\)", sql).group(1))
    assert width >= 30                         # 10 個中文 = 30 位元組（UTF-8）
    t2 = mk([["x" * 4001, 1]], [("A", "TEXT"), ("N", "NUMBER")])
    res = generate_all([t2], opts())
    assert res.failed_tables == ["T"]


def test_date_column_uses_to_date_in_outer_select():
    t = mk([[datetime(2026, 6, 30), "a"], [None, "b"], ["2026/07/01", "c"]], [("D", "DATE"), ("A", "TEXT")])
    res = generate_all([t], opts())
    assert res.ok_tables == ["T"], res.issues
    assert "TO_DATE(D,'YYYY/MM/DD') AS D" in res.merged
    rows = reassemble(res.merged)
    assert [r[0] for r in rows] == ["2026/06/30", None, "2026/07/01"]


def test_bad_values_are_errors():
    t = mk([["a", "12abc"]], [("A", "TEXT"), ("N", "NUMBER")])
    assert generate_all([t], opts()).failed_tables == ["T"]


def test_big5_unencodable_is_escaped_not_failed():
    t = mk([["正常", 1], ["😀𠀀", 2]], [("A", "TEXT"), ("N", "NUMBER")])
    res = generate_all([t], opts(encoding="cp950"))
    assert res.ok_tables == ["T"], res.issues
    res.merged.encode("cp950")                 # 整份 SQL 可用 Big5 寫檔
    assert "\\ud83d\\ude00" in res.merged
    assert reassemble(res.merged)[1][0] == "😀𠀀"


def test_union_mode_uses_distinct():
    t = mk([["a", 1], ["a", 1]], [("A", "TEXT"), ("N", "NUMBER")])
    sql = generate_all([t], opts(union_all=False)).merged
    assert "SELECT DISTINCT A, N" in sql


def test_header_row_and_short_rows():
    t = mk([["A", "N"], ["x", 1], ["y"]], [("A", "TEXT"), ("N", "NUMBER")])
    res = generate_all([t], opts(header_row=True))
    assert reassemble(res.merged) == [["x", Decimal(1)], ["y", None]]


def test_auto_mode_threshold():
    o = Options(auto_threshold_rows=200)
    assert decide_mode(200, o) == "dual" and decide_mode(201, o) == "json"
    assert decide_mode(5, Options(output_mode="json")) == "json"
    assert decide_mode(10 ** 6, Options(output_mode="dual")) == "dual"
    small = mk([["a", 1]] * 3, [("A", "TEXT"), ("N", "NUMBER")], "S1")
    big = mk([["a", 1]] * 250, [("A", "TEXT"), ("N", "NUMBER")], "B1")
    res = generate_all([small, big], Options(header_row=False))
    assert res.table_stats["S1"].mode == "dual" and res.table_stats["B1"].mode == "json"
    assert "SELECT 'a' AS A, 1 AS N FROM DUAL" in res.individual["S1"]
    assert "JSON_TABLE(" in res.individual["B1"]


def test_leading_zero_text_kept_and_numbers_exact():
    t = mk([["0001", Decimal("0000.0")]], [("A", "TEXT"), ("N", "NUMBER")])
    rows = reassemble(generate_all([t], opts()).merged)
    assert rows[0][0] == "0001"
    assert rows[0][1] == Decimal("0000.0")


def test_30_columns_wide_table():
    cols = [(f"C{i}", "NUMBER" if i % 3 == 0 else "TEXT") for i in range(30)]
    rows = [[(i * 1.5 if c[1] == "NUMBER" else f"v{i}") for c in cols] for i in range(40)]
    res = generate_all([mk(rows, cols)], opts(rows_per_block=15))
    assert res.ok_tables == ["T"]
    assert len(reassemble(res.merged)) == 40
    assert "PATH '$[29]'" in res.merged
