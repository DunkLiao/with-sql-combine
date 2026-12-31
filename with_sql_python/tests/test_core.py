# -*- coding: utf-8 -*-
"""核心邏輯測試：python -m pytest tests"""
import os
import sys
from datetime import datetime

import openpyxl
import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.excel_reader import ToolFormatError, load_tool_workbook, save_config_to_workbook  # noqa: E402
from core.models import Options  # noqa: E402
from core.sql_builder import convert_cell, generate_all  # noqa: E402
from core.writer import write_outputs  # noqa: E402


def make_book(path, params, config, sheets):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "WithTable_參數"
    ws.append(["資料表名稱", "資料表對照工作頁名稱"])
    for r in params:
        ws.append(r)
    ws = wb.create_sheet("表格設定")
    ws.append(["資料表名稱", "資料表欄位名稱", "欄位型態"])
    for r in config:
        ws.append(r)
    for name, rows in sheets.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    wb.save(path)
    return path


@pytest.fixture
def book(tmp_path):
    return make_book(
        str(tmp_path / "t.xlsx"),
        [["T_A", "A"], ["T_MISSING", "沒有這頁"], ["T_B", "B"]],
        [["T_A", "id", "TEXT"], ["T_A", "amt", "NUMBER"], ["T_A", "dt", "DATE"],
         ["T_B", "k", "TEXT"]],
        {"A": [["ID", "AMT", "DT"], ["X'1", 1234.5, datetime(2026, 6, 15)],
               ["X'1", 1234.5, datetime(2026, 6, 15)], ["Y", None, None]],
         "B": [["K"], ["b1"]]})


def test_union_all_keeps_duplicates_and_missing_sheet_isolated(book):
    tables, cfg, issues = load_tool_workbook(book)
    res = generate_all(tables, Options())
    assert res.ok_tables == ["T_A", "T_B"]           # 不會沿用上一張表
    assert res.failed_tables == ["T_MISSING"]
    sql = res.individual["T_A"]
    assert sql.count("UNION ALL") == 2
    assert "'X''1' AS ID, 1234.5 AS AMT, TO_DATE('2026/06/15','YYYY/MM/DD') AS DT FROM DUAL" in sql
    assert "SELECT 'Y' AS ID, NULL AS AMT, NULL AS DT FROM DUAL" in sql
    assert res.merged.startswith("WITH T_A AS (") and ",\nT_B AS (" in res.merged


def test_header_off_includes_first_row(book):
    tables, _, _ = load_tool_workbook(book)
    tables[0].columns[1].type = "TEXT"
    tables[0].columns[2].type = "TEXT"
    res = generate_all(tables, Options(header_row=False, union_all=False))
    assert "'ID' AS ID" in res.individual["T_A"]
    assert " UNION\n" in res.individual["T_A"] and "UNION ALL" not in res.individual["T_A"]


def test_number_conversion():
    o = Options()
    assert convert_cell(5.0, "NUMBER", o)[0] == "5"
    assert convert_cell(0.1, "NUMBER", o)[0] == "0.1"
    assert convert_cell(1e-7, "NUMBER", o)[0] == "0.0000001"
    lit, lvl, _ = convert_cell("1,234", "NUMBER", o)
    assert lit == "1234" and lvl == "警告"
    assert convert_cell("5%", "NUMBER", o)[1] == "錯誤"
    assert convert_cell(True, "NUMBER", o)[1] == "錯誤"


def test_big5_unencodable_char_dual(tmp_path):
    p = make_book(str(tmp_path / "e.xlsx"), [["T", "S"]], [["T", "C", "TEXT"]],
                  {"S": [["C"], ["正常"], ["😀"]]})
    tables, _, _ = load_tool_workbook(p)
    res = generate_all(tables, Options(output_mode="dual"))
    assert res.failed_tables == ["T"]
    res2 = generate_all(tables, Options(output_mode="dual", encoding="utf-8"))
    assert res2.ok_tables == ["T"]


def test_zero_padded_and_quote_ident(tmp_path):
    p = str(tmp_path / "z.xlsx")
    make_book(p, [["T", "S"]], [["T", "序號", "TEXT"]], {"S": [["序號"], [1]]})
    wb = openpyxl.load_workbook(p)
    wb["S"]["A2"].number_format = "0000"
    wb.save(p)
    tables, _, _ = load_tool_workbook(p)
    res = generate_all(tables, Options(quote_ident=True))
    assert "'0001' AS \"序號\"" in res.merged


def test_csv_source_and_write(tmp_path):
    (tmp_path / "d.csv").write_text("K,N\nab,3\n", encoding="cp950")
    p = make_book(str(tmp_path / "c.xlsx"), [["T", "d.csv"]], [["T", "K", "TEXT"], ["T", "N", "NUMBER"]], {})
    tables, _, _ = load_tool_workbook(p)
    res = generate_all(tables, Options(append_main_select=True))
    assert res.merged.endswith("SELECT * FROM T")
    paths = write_outputs(res, Options(), str(tmp_path / "out"))
    assert len(paths) == 2
    assert "'ab' AS K, 3 AS N" in open(paths[-1], encoding="cp950").read()


def test_bad_header_format(tmp_path):
    p = str(tmp_path / "bad.xlsx")
    wb = openpyxl.Workbook()
    wb.active.title = "WithTable_參數"
    wb.create_sheet("表格設定")
    wb.save(p)
    with pytest.raises(ToolFormatError):
        load_tool_workbook(p)


def test_save_config_back(book):
    tables, cfg, _ = load_tool_workbook(book)
    cfg["T_B"].append(type(cfg["T_B"][0])("NEW", "NUMBER"))
    backup = save_config_to_workbook(book, cfg)
    assert os.path.isfile(backup)
    tables2, cfg2, _ = load_tool_workbook(book)
    assert [c.name for c in cfg2["T_B"]] == ["K", "NEW"]
