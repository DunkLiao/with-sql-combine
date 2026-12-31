# -*- coding: utf-8 -*-
"""JSON_TABLE 輸出：JSON 跳脫、依位元組切段、分區塊、組出 CTE。

設計重點
- 資料以「陣列的陣列」表示：[["T0001",0.0125,"2026/06/30"],["T0002",null,"..."]]
- JSON 內的單引號、& 一律寫成 \\u0027、\\u0026，字串常值中就不會出現 '' 與替代變數問題。
- 字串常值上限 4000 位元組，因此切成多段，以 TO_CLOB('…') || TO_CLOB('…') 接回。
- 切段以「整列」為單位；單列超過上限才依字元切開（接回後仍是完整 JSON）。
- 每 N 列／每 M 位元組為一個區塊，區塊間以 UNION ALL 連接，避免單一運算式串接過多段。
"""
from __future__ import annotations

from json.encoder import encode_basestring as _json_str
from typing import Iterable, List, Sequence, Tuple

from .models import Options

MAX_VARCHAR2 = 4000


# ---------------------------------------------------------------- 基本工具
def byte_len(s: str) -> int:
    """UTF-8 位元組數（資料庫為 Big5 時只會更少，屬保守估算）。"""
    return len(s) if s.isascii() else len(s.encode("utf-8"))


def json_string(s: str) -> str:
    """JSON 字串（含前後雙引號）；單引號與 & 改成 \\u 跳脫。"""
    return _json_str(s).replace("&", "\\u0026").replace("'", "\\u0027")


def escape_unencodable(s: str, encoding: str) -> str:
    """把目標編碼無法表示的字元改寫成 \\uXXXX（非 BMP 字元用代理對）。"""
    out: List[str] = []
    for ch in s:
        try:
            ch.encode(encoding)
            out.append(ch)
        except UnicodeEncodeError:
            cp = ord(ch)
            if cp > 0xFFFF:
                cp -= 0x10000
                out.append("\\u%04x\\u%04x" % (0xD800 + (cp >> 10), 0xDC00 + (cp & 0x3FF)))
            else:
                out.append("\\u%04x" % cp)
    return "".join(out)


def varchar_width(max_bytes: int) -> int:
    """依實際資料最大位元組數決定 VARCHAR2 寬度（加 25% 餘裕，最小 4）。"""
    return max(4, -(-max_bytes * 5 // 4))


# ---------------------------------------------------------------- 切段／分區塊
def split_oversize(text: str, limit: int) -> List[str]:
    parts: List[str] = []
    cur: List[str] = []
    n = 0
    for ch in text:
        b = byte_len(ch)
        if n + b > limit and cur:
            parts.append("".join(cur))
            cur, n = [], 0
        cur.append(ch)
        n += b
    if cur:
        parts.append("".join(cur))
    return parts


def chunk_tokens(tokens: Iterable[str], limit: int) -> List[str]:
    """把一串 token（每個 token 是一列，已含分隔逗號）併成不超過 limit 位元組的段。"""
    pieces: List[str] = []
    cur: List[str] = []
    n = 0
    for tk in tokens:
        b = byte_len(tk)
        if b > limit:                      # 單列過長：獨立依字元切
            if cur:
                pieces.append("".join(cur))
                cur, n = [], 0
            pieces.extend(split_oversize(tk, limit))
            continue
        if n + b > limit:
            pieces.append("".join(cur))
            cur, n = [], 0
        cur.append(tk)
        n += b
    if cur:
        pieces.append("".join(cur))
    return pieces


def partition_blocks(row_texts: Sequence[str], rows_per_block: int, block_bytes: int) -> List[Tuple[int, int]]:
    """回傳每個區塊的 (起, 迄) 索引（迄不含）。"""
    spans: List[Tuple[int, int]] = []
    start, n_bytes = 0, 0
    for i, t in enumerate(row_texts):
        n_bytes += byte_len(t) + 1
        if (i + 1 - start) >= rows_per_block or n_bytes >= block_bytes:
            spans.append((start, i + 1))
            start, n_bytes = i + 1, 0
    if start < len(row_texts):
        spans.append((start, len(row_texts)))
    return spans


def block_pieces(rows: Sequence[str], chunk_bytes: int) -> List[str]:
    """一個區塊的列 -> 字串常值片段清單（接起來就是完整 JSON 陣列）。"""
    n = len(rows)
    tokens = []
    for i, r in enumerate(rows):
        pre = "[" if i == 0 else ""
        post = "]" if i == n - 1 else ","
        tokens.append(pre + r + post)
    return chunk_tokens(tokens, chunk_bytes)


# ---------------------------------------------------------------- 組 CTE
def _jt_block(pieces: List[str], coldefs: str, ind: str, q: str, select_prefix: str) -> str:
    if len(pieces) == 1:
        expr = f"{ind}  '{pieces[0]}'"
    else:
        expr = " ||\n".join(f"{ind}  TO_CLOB('{p}')" for p in pieces)
    return (f"{ind}SELECT {select_prefix}* FROM JSON_TABLE(\n{expr},\n"
            f"{ind}  '$[*]'{q}\n{ind}  COLUMNS (\n{coldefs}\n{ind}  )\n{ind})")


def build_json_table_cte(name: str,
                         cols: Sequence[Tuple[str, str]],      # (欄位識別字, 型態)
                         widths: Sequence[int],                # 各欄 VARCHAR2 寬度（NUMBER 忽略）
                         blocks: Sequence[List[str]],          # 每區塊的字串片段
                         opt: Options,
                         date_fmt: str) -> str:
    q = " ERROR ON ERROR" if opt.json_error_on_error else ""
    hint = "/*+ MATERIALIZE */ " if opt.materialize else ""
    has_date = any(t == "DATE" for _, t in cols)
    outer = len(blocks) > 1 or has_date or not opt.union_all

    def coldefs(ind: str) -> str:
        lines = []
        for i, (ident, t) in enumerate(cols):
            typ = "NUMBER" if t == "NUMBER" else f"VARCHAR2({widths[i]})"
            lines.append(f"{ind}    {ident} {typ} PATH '$[{i}]'{q}")
        return ",\n".join(lines)

    if not outer:
        body = _jt_block(blocks[0], coldefs("  "), "  ", q, hint)
        return f"{name} AS (\n{body}\n)"

    ind = "    "
    inner = "\n  UNION ALL\n".join(_jt_block(b, coldefs(ind), ind, q, "") for b in blocks)
    sel = []
    for ident, t in cols:
        sel.append(f"TO_DATE({ident},'{date_fmt}') AS {ident}" if t == "DATE" else ident)
    distinct = "DISTINCT " if not opt.union_all else ""
    return (f"{name} AS (\n  SELECT {hint}{distinct}" + ", ".join(sel) + "\n  FROM (\n"
            + inner + "\n  )\n)")
