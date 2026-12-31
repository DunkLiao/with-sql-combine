# -*- coding: utf-8 -*-
"""資料模型：欄位、資料表、產生選項、檢查結果。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Tuple

VALID_TYPES = ("TEXT", "NUMBER", "DATE")

# 介面顯示名稱 -> Python 編碼名稱（預設 Big5）
ENCODINGS: Dict[str, str] = {
    "Big5 (cp950)": "cp950",
    "UTF-8": "utf-8",
    "UTF-8 含 BOM": "utf-8-sig",
}
DEFAULT_ENCODING = "cp950"

DATE_FORMATS = ["YYYY/MM/DD", "YYYY-MM-DD", "YYYYMMDD", "YYYY/MM/DD HH24:MI:SS"]

# 輸出模式：值 -> 介面顯示名稱
OUTPUT_MODES: Dict[str, str] = {
    "auto": "自動（筆數超過門檻改用 JSON_TABLE）",
    "dual": "逐筆 SELECT … FROM DUAL",
    "json": "JSON_TABLE（多欄，適合大量資料）",
}
MODE_DUAL, MODE_JSON = "dual", "json"

# 參數合理範圍（chunk_bytes 預設 2000：低於 Oracle 字串常值 4000 位元組上限，
# 且單行不會超過 SQL*Plus 的 2499 字元限制）
CHUNK_BYTES_RANGE = (500, 3500)
ROWS_PER_BLOCK_RANGE = (1, 100000)
BLOCK_BYTES_RANGE = (10_000, 2_000_000)
THRESHOLD_RANGE = (0, 10_000_000)

LEVEL_ERROR = "錯誤"
LEVEL_WARN = "警告"
LEVEL_INFO = "提示"


@dataclass
class ColumnSpec:
    name: str
    type: str = "TEXT"


@dataclass
class TableSpec:
    table_name: str
    source_name: str                      # 工作頁名稱，或 .csv 檔路徑
    columns: List[ColumnSpec] = field(default_factory=list)
    # (原始列號, 該列值) ；已排除整列空白的列
    raw_rows: List[Tuple[int, List[Any]]] = field(default_factory=list)
    enabled: bool = True
    load_error: str = ""
    is_csv: bool = False


@dataclass
class Options:
    union_all: bool = True            # True: UNION ALL（保留重複列）
    header_row: bool = True           # True: 資料頁第 1 列為標題
    quote_ident: bool = False         # 欄位名稱加雙引號
    append_main_select: bool = False  # 結尾附 SELECT * FROM 第一張表
    write_individual: bool = True     # 每張表各輸出一個 txt
    encoding: str = DEFAULT_ENCODING
    date_format: str = "YYYY/MM/DD"
    output_dir: str = ""              # 空白 = 與 Excel 同資料夾
    merged_file_name: str = "合併WITH指令.txt"
    # ---- 大量資料（JSON_TABLE）----
    output_mode: str = "auto"         # auto / dual / json
    auto_threshold_rows: int = 200    # auto 模式：資料筆數超過此值改用 JSON_TABLE
    chunk_bytes: int = 2000           # 每個字串常值最多位元組數（UTF-8 估算）
    rows_per_block: int = 1000        # 每個 JSON_TABLE 區塊最多列數
    block_bytes: int = 300_000        # 每個 JSON_TABLE 區塊 JSON 最大位元組數
    json_error_on_error: bool = True  # JSON_TABLE 加 ERROR ON ERROR（欄寬不足時報錯而非靜默變 NULL）
    materialize: bool = False         # CTE 加 /*+ MATERIALIZE */


@dataclass
class TableStat:
    mode: str = MODE_DUAL
    rows: int = 0
    blocks: int = 0
    chunks: int = 0
    json_bytes: int = 0
    sql_chars: int = 0


@dataclass
class Issue:
    level: str
    table: str
    cell: str
    message: str


@dataclass
class GenerateResult:
    individual: Dict[str, str] = field(default_factory=dict)   # 表名 -> SQL
    merged: str = ""
    issues: List[Issue] = field(default_factory=list)
    ok_tables: List[str] = field(default_factory=list)
    failed_tables: List[str] = field(default_factory=list)
    row_counts: Dict[str, int] = field(default_factory=dict)
    table_stats: Dict[str, TableStat] = field(default_factory=dict)
