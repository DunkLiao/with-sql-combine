# -*- coding: utf-8 -*-
"""將資料列轉成 Oracle WITH 指令（逐筆 DUAL／JSON_TABLE），並同時做資料檢查。"""
from __future__ import annotations

import math
import re
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Any, List, Optional, Tuple

from openpyxl.utils import get_column_letter
from openpyxl.utils.datetime import from_excel

from . import json_table as jt
from .models import (CHUNK_BYTES_RANGE, BLOCK_BYTES_RANGE, ROWS_PER_BLOCK_RANGE,
                     LEVEL_ERROR, LEVEL_INFO, LEVEL_WARN, MODE_DUAL, MODE_JSON,
                     GenerateResult, Issue, Options, TableSpec, TableStat)

EXCEL_ERRORS = {"#N/A", "#VALUE!", "#REF!", "#DIV/0!", "#NUM!", "#NAME?", "#NULL!"}
_ORACLE_TOKENS = [("HH24", "%H"), ("YYYY", "%Y"), ("MM", "%m"), ("DD", "%d"),
                  ("MI", "%M"), ("SS", "%S")]
_PLAIN_IDENT = re.compile(r"^[A-Za-z][A-Za-z0-9_$#]*$")
BIG_TABLE_ROWS = 5000
MAX_LITERAL_BYTES = 4000


# ---------------------------------------------------------------- 日期格式
def oracle_fmt_to_py(fmt: str) -> str:
    out = fmt
    for ora, py in _ORACLE_TOKENS:
        out = out.replace(ora, py)
    return out


def check_date_format(fmt: str) -> Optional[str]:
    """回傳錯誤訊息；格式可用時回傳 None。"""
    rest = fmt
    for ora, _ in _ORACLE_TOKENS:
        rest = rest.replace(ora, "")
    if not fmt.strip():
        return "日期格式不可空白"
    if re.search(r"[A-Za-z]", rest):
        return f"日期格式「{fmt}」含不支援的代碼，僅支援 YYYY、MM、DD、HH24、MI、SS"
    return None


def _fmt_date(v: Any, opt: Options) -> str:
    if isinstance(v, datetime):
        return v.strftime(oracle_fmt_to_py(opt.date_format))
    if isinstance(v, date):
        return datetime(v.year, v.month, v.day).strftime(oracle_fmt_to_py(opt.date_format))
    if isinstance(v, time):
        return v.strftime("%H:%M:%S")
    return str(v)


# ---------------------------------------------------------------- 數值
def _dec_text(d: Decimal) -> str:
    """Decimal -> 十進位文字（不用科學記號、不受 Decimal 運算精度影響）。"""
    s = format(d, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return "0" if s in ("", "-0") else s


def _number_text(v: Any) -> Tuple[Optional[str], Optional[str], str]:
    """回傳 (數值文字, 等級, 訊息)。"""
    if isinstance(v, bool):
        return None, LEVEL_ERROR, f"數字欄位不可為布林值 {v}"
    if isinstance(v, int):
        return str(v), None, ""
    if isinstance(v, float):
        if not math.isfinite(v):
            return None, LEVEL_ERROR, f"數字欄位值無效：{v}"
        d = Decimal(repr(v))
    elif isinstance(v, Decimal):
        d = v
    else:
        s = str(v).strip()
        level, msg = None, ""
        if "," in s:
            s = s.replace(",", "")
            level, msg = LEVEL_WARN, f"已移除千分位逗號：{v}"
        try:
            d = Decimal(s)
        except InvalidOperation:
            return None, LEVEL_ERROR, f"數字欄位含非數字內容：「{v}」"
        if not d.is_finite():
            return None, LEVEL_ERROR, f"數字欄位值無效：「{v}」"
        return _dec_text(d), level, msg
    if not d.is_finite():
        return None, LEVEL_ERROR, f"數字欄位值無效：{v}"
    return _dec_text(d), None, ""


# ---------------------------------------------------------------- 單一儲存格
def normalize_cell(v: Any, ctype: str, opt: Options) -> Tuple[str, Optional[str], Optional[str], str]:
    """統一的儲存格轉換，回傳 (kind, payload, 等級, 訊息)。
    kind: null / num（payload 為數值文字）/ date（payload 為已格式化字串）/ text。"""
    if v is None or (isinstance(v, str) and v.strip() == ""):
        return "null", None, None, ""

    if ctype == "NUMBER":
        txt, level, msg = _number_text(v)
        return ("null", None, level, msg) if txt is None else ("num", txt, level, msg)

    if ctype == "DATE":
        if isinstance(v, (datetime, date)):
            d = v
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            try:
                d = from_excel(v)
            except Exception:
                return "null", None, LEVEL_ERROR, f"無法轉成日期：{v}"
        else:
            s = str(v).strip()
            try:
                d = datetime.strptime(s, oracle_fmt_to_py(opt.date_format))
            except ValueError:
                return "null", None, LEVEL_ERROR, f"日期「{s}」不符合格式 {opt.date_format}"
        return "date", _fmt_date(d, opt), None, ""

    # TEXT
    level, msg = None, ""
    if isinstance(v, (datetime, date, time)):
        s = _fmt_date(v, opt)
    elif isinstance(v, float) and v.is_integer():
        s = str(int(v))
    elif isinstance(v, float):
        s = repr(v)
    else:
        s = str(v)
    if s in EXCEL_ERRORS:
        level, msg = LEVEL_WARN, f"儲存格為 Excel 錯誤值 {s}"
    return "text", s, level, msg


def convert_cell(v: Any, ctype: str, opt: Options) -> Tuple[str, Optional[str], str]:
    """把儲存格值轉成 SQL 常值（逐筆 DUAL 用），回傳 (常值, 等級, 訊息)。"""
    kind, p, level, msg = normalize_cell(v, ctype, opt)
    if kind == "null":
        return "NULL", level, msg
    if kind == "num":
        return p, level, msg
    if kind == "date":
        return f"TO_DATE('{p}','{opt.date_format}')", level, msg
    return "'" + p.replace("'", "''") + "'", level, msg


def ident(name: str, opt: Options) -> str:
    return f'"{name}"' if opt.quote_ident else name


def _cell_ref(t: TableSpec, row_no: int, col_idx: int) -> str:
    if t.is_csv:
        return f"第{row_no}列第{col_idx + 1}欄"
    return f"{get_column_letter(col_idx + 1)}{row_no}"


def _encodable(s: str, enc: str) -> Optional[str]:
    try:
        s.encode(enc)
        return None
    except UnicodeEncodeError as e:
        return s[e.start:e.end]


def _clamp(v: int, rng: Tuple[int, int]) -> int:
    return max(rng[0], min(rng[1], int(v)))


def decide_mode(n_rows: int, opt: Options) -> str:
    if opt.output_mode == "dual":
        return MODE_DUAL
    if opt.output_mode == "json":
        return MODE_JSON
    return MODE_JSON if n_rows > opt.auto_threshold_rows else MODE_DUAL


# ---------------------------------------------------------------- 單一資料表
def analyze_table(t: TableSpec, opt: Options) -> Tuple[Optional[str], List[Issue], Optional[TableStat]]:
    """檢查並轉換一張表，回傳 (CTE 文字, 檢查結果, 統計)；有錯誤時 CTE 為 None。"""
    issues: List[Issue] = []
    name = t.table_name

    def add(level, cell, msg):
        issues.append(Issue(level, name, cell, msg))

    if t.load_error:
        add(LEVEL_ERROR, "", t.load_error)
        return None, issues, None
    if not t.columns:
        add(LEVEL_ERROR, "", "「表格設定」中找不到此資料表的欄位設定")
        return None, issues, None

    if not _PLAIN_IDENT.match(name):
        add(LEVEL_WARN, "", f"資料表名稱「{name}」不是標準 Oracle 名稱（英文字母開頭，只含英數字、_、$、#）")
    bad = _encodable(name, opt.encoding)
    if bad:
        add(LEVEL_ERROR, "", f"資料表名稱含 {opt.encoding} 無法表示的字元「{bad}」")

    seen = set()
    for j, c in enumerate(t.columns):
        if not c.name.strip():
            add(LEVEL_ERROR, "", f"第 {j + 1} 個欄位名稱空白")
            continue
        if c.name in seen:
            add(LEVEL_ERROR, "", f"欄位名稱重複：{c.name}")
        seen.add(c.name)
        if not opt.quote_ident and not _PLAIN_IDENT.match(c.name):
            add(LEVEL_WARN, "", f"欄位名稱「{c.name}」含非英數字元，若資料庫不支援請勾選「欄位名稱加雙引號」")
        bad = _encodable(c.name, opt.encoding)
        if bad:
            add(LEVEL_ERROR, "", f"欄位名稱「{c.name}」含 {opt.encoding} 無法表示的字元「{bad}」")

    ncols = len(t.columns)
    rows = list(t.raw_rows)
    if not rows:
        add(LEVEL_ERROR, "", "資料來源沒有任何資料")
        return None, issues, None

    def width(vals):
        w = len(vals)
        while w and (vals[w - 1] is None or str(vals[w - 1]).strip() == ""):
            w -= 1
        return w

    if opt.header_row:
        hdr_no, header = rows[0]
        rows = rows[1:]
        hw = width(header)
        if hw < ncols:
            add(LEVEL_ERROR, "", f"標題列（第 {hdr_no} 列）欄數 {hw} 少於設定的欄位數 {ncols}")
        for j, c in enumerate(t.columns):
            h = header[j] if j < len(header) else None
            if h is not None and str(h).strip() and str(h).strip().upper() != c.name.upper():
                add(LEVEL_WARN, _cell_ref(t, hdr_no, j), f"標題「{h}」與設定欄位「{c.name}」不同（依欄位順序對應）")
    else:
        mw = max(width(v) for _, v in rows)
        if mw < ncols:
            add(LEVEL_WARN, "", f"資料最多只有 {mw} 欄，少於設定的欄位數 {ncols}，不足的欄位以 NULL 帶入")

    if not rows:
        add(LEVEL_ERROR, "", "沒有資料列（只有標題列）")
        return None, issues, None

    mode = decide_mode(len(rows), opt)
    if mode == MODE_JSON:
        cte, stat = _build_json(t, rows, opt, add)
    else:
        cte, stat = _build_dual(t, rows, opt, add)

    if any(i.level == LEVEL_ERROR for i in issues):
        return None, issues, None
    stat.sql_chars = len(cte)
    return cte, issues, stat


def _build_dual(t: TableSpec, rows, opt: Options, add) -> Tuple[str, TableStat]:
    lines: List[str] = []
    for row_no, vals in rows:
        parts = []
        for j, c in enumerate(t.columns):
            v = vals[j] if j < len(vals) else None
            lit, level, msg = convert_cell(v, c.type, opt)
            ref = _cell_ref(t, row_no, j)
            if level:
                add(level, ref, msg)
            if c.type == "TEXT" and lit != "NULL":
                bad = _encodable(lit, opt.encoding)
                if bad:
                    add(LEVEL_ERROR, ref, f"含 {opt.encoding} 無法表示的字元「{bad}」，可改用 UTF-8 輸出或 JSON_TABLE 模式")
                elif len(lit.encode(opt.encoding)) - 2 > MAX_LITERAL_BYTES:
                    add(LEVEL_WARN, ref, f"文字超過 {MAX_LITERAL_BYTES} 位元組，Oracle 可能出現 ORA-01704")
            parts.append(f"{lit} AS {ident(c.name, opt)}")
        lines.append("SELECT " + ", ".join(parts) + " FROM DUAL")

    if len(lines) > BIG_TABLE_ROWS:
        add(LEVEL_INFO, "", f"共 {len(lines)} 筆，逐筆 DUAL 寫法執行會很慢，建議改用 JSON_TABLE 模式")
    cte = build_dual_cte(t.table_name, lines, opt)
    return cte, TableStat(mode=MODE_DUAL, rows=len(lines))


def build_dual_cte(table_name: str, lines: List[str], opt: Options) -> str:
    sep = " UNION ALL\n" if opt.union_all else " UNION\n"
    return f"{table_name} AS (\n" + sep.join(lines) + "\n)"


def _build_json(t: TableSpec, rows, opt: Options, add) -> Tuple[Optional[str], TableStat]:
    cols = t.columns
    ncols = len(cols)
    types = [c.type for c in cols]
    max_bytes = [0] * ncols
    row_texts: List[str] = []
    n_escaped, first_escaped = 0, ""
    enc = opt.encoding

    for row_no, vals in rows:
        parts = []
        for j in range(ncols):
            v = vals[j] if j < len(vals) else None
            kind, p, level, msg = normalize_cell(v, types[j], opt)
            if level:
                add(level, _cell_ref(t, row_no, j), msg)
            if kind == "null":
                parts.append("null")
            elif kind == "num":
                parts.append(p)
            else:
                b = jt.byte_len(p)
                if b > max_bytes[j]:
                    max_bytes[j] = b
                parts.append(jt.json_string(p))
        text = "[" + ",".join(parts) + "]"
        try:
            text.encode(enc)
        except UnicodeEncodeError:
            text = jt.escape_unencodable(text, enc)
            n_escaped += 1
            if not first_escaped:
                first_escaped = f"第 {row_no} 列"
        row_texts.append(text)

    if n_escaped:
        add(LEVEL_INFO, "", f"{n_escaped} 列（首列：{first_escaped}）含 {enc} 無法表示的字元，已轉成 \\uXXXX 跳脫（Oracle 讀取後會還原）")

    # 欄寬：依實際資料最大位元組數決定
    widths = [0] * ncols
    for j, c in enumerate(cols):
        if types[j] == "NUMBER":
            continue
        w = jt.varchar_width(max_bytes[j])
        if max_bytes[j] > jt.MAX_VARCHAR2:
            add(LEVEL_ERROR, "", f"欄位「{c.name}」最長 {max_bytes[j]} 位元組，超過 JSON_TABLE VARCHAR2 上限 {jt.MAX_VARCHAR2}")
        widths[j] = min(w, jt.MAX_VARCHAR2)

    chunk = _clamp(opt.chunk_bytes, CHUNK_BYTES_RANGE)
    rpb = _clamp(opt.rows_per_block, ROWS_PER_BLOCK_RANGE)
    bb = _clamp(opt.block_bytes, BLOCK_BYTES_RANGE)
    spans = jt.partition_blocks(row_texts, rpb, bb)
    blocks = [jt.block_pieces(row_texts[a:b], chunk) for a, b in spans]

    json_bytes = sum(jt.byte_len(p) for blk in blocks for p in blk)
    stat = TableStat(mode=MODE_JSON, rows=len(row_texts), blocks=len(blocks),
                     chunks=sum(len(b) for b in blocks), json_bytes=json_bytes)
    col_defs = [(ident(c.name, opt), c.type) for c in cols]
    cte = jt.build_json_table_cte(t.table_name, col_defs, widths, blocks, opt, opt.date_format)
    return cte, stat


# ---------------------------------------------------------------- 全部
def _describe(stat: TableStat) -> str:
    if stat.mode == MODE_JSON:
        return (f"輸出模式 JSON_TABLE：{stat.rows:,} 筆，{stat.blocks:,} 個區塊、{stat.chunks:,} 段，"
                f"JSON 約 {stat.json_bytes / 1e6:.2f} MB")
    return f"輸出模式 逐筆 DUAL：{stat.rows:,} 筆"


def generate_all(tables: List[TableSpec], opt: Options) -> GenerateResult:
    res = GenerateResult()
    err = check_date_format(opt.date_format)
    if err:
        res.issues.append(Issue(LEVEL_ERROR, "（全部）", "", err))
        res.failed_tables = [t.table_name for t in tables if t.enabled]
        return res

    ctes: List[str] = []
    for t in tables:
        if not t.enabled:
            continue
        cte, issues, stat = analyze_table(t, opt)
        res.issues.extend(issues)
        if cte is None:
            res.failed_tables.append(t.table_name)
            continue
        ctes.append(cte)
        res.ok_tables.append(t.table_name)
        res.row_counts[t.table_name] = stat.rows
        res.table_stats[t.table_name] = stat
        res.issues.append(Issue(LEVEL_INFO, t.table_name, "", _describe(stat)))
        sql = "WITH " + cte
        if opt.append_main_select:
            sql += f"\nSELECT * FROM {t.table_name}"
        res.individual[t.table_name] = sql

    if ctes:
        res.merged = "WITH " + ",\n".join(ctes)
        if opt.append_main_select:
            res.merged += f"\nSELECT * FROM {res.ok_tables[0]}"
    return res
