# -*- coding: utf-8 -*-
"""輸出 SQL 文字檔。"""
from __future__ import annotations

import os
import re
from typing import List

from .models import GenerateResult, Options


def safe_file_name(name: str) -> str:
    return re.sub(r'[\\/:*?"<>|]', "_", name).strip() or "未命名"


def resolve_output_dir(opt: Options, excel_path: str) -> str:
    if opt.output_dir.strip():
        return opt.output_dir.strip()
    return os.path.dirname(os.path.abspath(excel_path)) if excel_path else os.getcwd()


def _write(path: str, text: str, enc: str) -> None:
    with open(path, "w", encoding=enc, newline="\r\n") as f:
        f.write(text + "\n")


def write_outputs(res: GenerateResult, opt: Options, out_dir: str) -> List[str]:
    """寫出各表 txt 與合併檔（全部處理完才寫一次），回傳寫出的檔案清單。"""
    os.makedirs(out_dir, exist_ok=True)
    written = []
    if opt.write_individual:
        for tname, sql in res.individual.items():
            p = os.path.join(out_dir, safe_file_name(tname) + ".txt")
            _write(p, sql, opt.encoding)
            written.append(p)
    if res.merged:
        name = opt.merged_file_name.strip() or "合併WITH指令.txt"
        if not name.lower().endswith(".txt"):
            name += ".txt"
        p = os.path.join(out_dir, safe_file_name(name))
        _write(p, res.merged, opt.encoding)
        written.append(p)
    return written
