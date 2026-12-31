# -*- coding: utf-8 -*-
"""讀取 WITH指令組成工具 的 Excel（參數頁、表格設定、資料頁），以及 CSV 資料來源。"""
from __future__ import annotations

import csv
import os
import re
import shutil
from collections import OrderedDict
from datetime import datetime
from typing import Any, List, Tuple

import openpyxl

from .models import (LEVEL_WARN, VALID_TYPES, ColumnSpec, Issue, TableSpec)

PARAM_SHEET = "WithTable_參數"
CONFIG_SHEET = "表格設定"
PARAM_HEADERS = ("資料表名稱", "資料表對照工作頁名稱")
CONFIG_HEADERS = ("資料表名稱", "資料表欄位名稱", "欄位型態")

_ZERO_PAD_FMT = re.compile(r"0{2,}")


class ToolFormatError(Exception):
    """Excel 檔格式不符。"""


def _s(v: Any) -> str:
    return "" if v is None else str(v).strip()


def _is_blank_row(vals: List[Any]) -> bool:
    for v in vals:
        if v is not None and not (isinstance(v, str) and v.strip() == ""):
            return False
    return True


def _needs_format_check(wb) -> bool:
    """活頁簿是否用到 0000 這類「補零」數字格式；沒有的話可走較快的讀取路徑。"""
    try:
        return any(_ZERO_PAD_FMT.fullmatch(f) for f in wb._number_formats)
    except Exception:          # 取不到格式清單時，走保守路徑
        return True


def _read_sheet_rows(ws, check_format: bool = True) -> List[Tuple[int, List[Any]]]:
    try:
        ws.reset_dimensions()          # 避免檔案記錄的範圍不正確而漏讀
    except AttributeError:
        pass
    rows = []
    if not check_format:               # 快速路徑：只取值（大量資料時快很多）
        for idx, vals in enumerate(ws.iter_rows(values_only=True), start=1):
            if not _is_blank_row(vals):
                rows.append((idx, vals))
        return rows
    for idx, cells in enumerate(ws.iter_rows(), start=1):
        vals = []
        for c in cells:
            v = c.value
            # 數字以 0000 這類格式顯示時（例如序號 0001），保留前導零；只在數值儲存格才查格式
            if v.__class__ in (int, float):
                fmt = c.number_format
                if fmt and fmt != "General" and _ZERO_PAD_FMT.fullmatch(fmt) and float(v).is_integer():
                    v = str(int(v)).zfill(len(fmt))
            vals.append(v)
        if not _is_blank_row(vals):
            rows.append((idx, vals))
    return rows


def read_csv_rows(path: str) -> List[Tuple[int, List[Any]]]:
    last_err = None
    for enc in ("utf-8-sig", "cp950"):
        try:
            with open(path, "r", encoding=enc, newline="") as f:
                rows = []
                for idx, vals in enumerate(csv.reader(f), start=1):
                    vals = list(vals)
                    if not _is_blank_row(vals):
                        rows.append((idx, vals))
                return rows
        except UnicodeDecodeError as e:
            last_err = e
    raise ToolFormatError(f"無法判讀 CSV 編碼（試過 UTF-8、Big5）：{last_err}")


def load_tool_workbook(path: str):
    """回傳 (tables, config_map, issues)。"""
    if not os.path.isfile(path):
        raise ToolFormatError(f"找不到檔案：{path}")
    issues: List[Issue] = []
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    check_fmt = _needs_format_check(wb)
    try:
        if PARAM_SHEET not in wb.sheetnames:
            raise ToolFormatError(f"找不到「{PARAM_SHEET}」工作表")
        if CONFIG_SHEET not in wb.sheetnames:
            raise ToolFormatError(f"找不到「{CONFIG_SHEET}」工作表")

        p_rows = _read_sheet_rows(wb[PARAM_SHEET], check_fmt)
        if not p_rows or p_rows[0][0] != 1 or tuple(_s(v) for v in p_rows[0][1][:2]) != PARAM_HEADERS:
            raise ToolFormatError(f"「{PARAM_SHEET}」第 1 列須為：{'、'.join(PARAM_HEADERS)}")

        c_rows = _read_sheet_rows(wb[CONFIG_SHEET], check_fmt)
        if not c_rows or c_rows[0][0] != 1 or tuple(_s(v) for v in c_rows[0][1][:3]) != CONFIG_HEADERS:
            raise ToolFormatError(f"「{CONFIG_SHEET}」第 1 列須為：{'、'.join(CONFIG_HEADERS)}")

        config: "OrderedDict[str, List[ColumnSpec]]" = OrderedDict()
        for row_no, vals in c_rows[1:]:
            vals = list(vals) + [None] * 3
            tname, fname, ftype = _s(vals[0]), _s(vals[1]).upper(), _s(vals[2]).upper()
            if not tname:
                continue
            cols = config.setdefault(tname, [])
            if not fname:
                issues.append(Issue(LEVEL_WARN, tname, f"{CONFIG_SHEET}!B{row_no}", "欄位名稱空白，已略過"))
                continue
            if ftype not in VALID_TYPES:
                issues.append(Issue(LEVEL_WARN, tname, f"{CONFIG_SHEET}!C{row_no}",
                                    f"欄位「{fname}」型態「{ftype}」不支援（僅 TEXT／NUMBER／DATE），已略過"))
                continue
            cols.append(ColumnSpec(fname, ftype))

        base_dir = os.path.dirname(os.path.abspath(path))
        tables: List[TableSpec] = []
        for row_no, vals in p_rows[1:]:
            vals = list(vals) + [None] * 2
            tname, src = _s(vals[0]), _s(vals[1])
            if not tname or not src:
                issues.append(Issue(LEVEL_WARN, tname or "（空白）", f"{PARAM_SHEET}!A{row_no}",
                                    "資料表名稱或工作頁名稱空白，已略過"))
                continue
            t = TableSpec(tname, src, config.setdefault(tname, []))
            # 每張表各自讀取，不會沿用上一張表的資料
            if src.lower().endswith(".csv"):
                t.is_csv = True
                csv_path = src if os.path.isabs(src) else os.path.join(base_dir, src)
                if os.path.isfile(csv_path):
                    try:
                        t.raw_rows = read_csv_rows(csv_path)
                    except ToolFormatError as e:
                        t.load_error = str(e)
                else:
                    t.load_error = f"找不到 CSV 檔：{csv_path}"
            elif src in wb.sheetnames:
                t.raw_rows = _read_sheet_rows(wb[src], check_fmt)
            else:
                t.load_error = f"找不到工作表「{src}」"
            tables.append(t)
    finally:
        wb.close()
    return tables, config, issues


def save_config_to_workbook(path: str, config) -> str:
    """把欄位設定寫回「表格設定」工作頁；寫入前先備份，回傳備份檔路徑。"""
    stem, ext = os.path.splitext(path)
    backup = f"{stem}_備份_{datetime.now():%Y%m%d_%H%M%S}{ext}"
    shutil.copy2(path, backup)
    wb = openpyxl.load_workbook(path, keep_vba=ext.lower() == ".xlsm")
    try:
        ws = wb[CONFIG_SHEET]
        if ws.max_row > 1:
            ws.delete_rows(2, ws.max_row - 1)
        for tname, cols in config.items():
            for c in cols:
                ws.append([tname, c.name, c.type])
        wb.save(path)
    finally:
        wb.close()
    return backup
