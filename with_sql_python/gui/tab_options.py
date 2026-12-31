# -*- coding: utf-8 -*-
"""頁籤 3：產生選項。"""
from __future__ import annotations

import tkinter as tk
from tkinter import filedialog, ttk

from core.models import (BLOCK_BYTES_RANGE, CHUNK_BYTES_RANGE, DATE_FORMATS, ENCODINGS,
                         OUTPUT_MODES, ROWS_PER_BLOCK_RANGE, THRESHOLD_RANGE, Options)


def _int(var, default: int, rng) -> int:
    try:
        v = int(float(str(var.get()).replace(",", "").strip()))
    except (ValueError, tk.TclError):
        v = default
    return max(rng[0], min(rng[1], v))


class OptionsTab(ttk.Frame):
    def __init__(self, master, app, opt: Options):
        super().__init__(master, padding=12)
        self.app = app
        self.v_union_all = tk.BooleanVar(value=opt.union_all)
        self.v_header = tk.BooleanVar(value=opt.header_row)
        self.v_quote = tk.BooleanVar(value=opt.quote_ident)
        self.v_main = tk.BooleanVar(value=opt.append_main_select)
        self.v_indiv = tk.BooleanVar(value=opt.write_individual)
        self.v_enc = tk.StringVar(value=self._enc_label(opt.encoding))
        self.v_date = tk.StringVar(value=opt.date_format)
        self.v_outdir = tk.StringVar(value=opt.output_dir)
        self.v_merged = tk.StringVar(value=opt.merged_file_name)
        self.v_mode = tk.StringVar(value=OUTPUT_MODES.get(opt.output_mode, OUTPUT_MODES["auto"]))
        self.v_threshold = tk.StringVar(value=str(opt.auto_threshold_rows))
        self.v_chunk = tk.StringVar(value=str(opt.chunk_bytes))
        self.v_rpb = tk.StringVar(value=str(opt.rows_per_block))
        self.v_bb = tk.StringVar(value=str(opt.block_bytes))
        self.v_err = tk.BooleanVar(value=opt.json_error_on_error)
        self.v_mat = tk.BooleanVar(value=opt.materialize)

        g1 = ttk.LabelFrame(self, text="SQL 內容", padding=8)
        g1.pack(fill="x")
        for var, text in [
            (self.v_union_all, "使用 UNION ALL（保留重複列；取消則去除重複列）"),
            (self.v_header, "資料頁第 1 列為標題（取消則第 1 列也當資料）"),
            (self.v_quote, "欄位名稱加雙引號（中文欄位名稱若資料庫不支援時勾選）"),
            (self.v_main, "結尾附主查詢範本 SELECT * FROM 第一張表"),
        ]:
            ttk.Checkbutton(g1, text=text, variable=var).pack(anchor="w", pady=2)
        row = ttk.Frame(g1)
        row.pack(anchor="w", pady=(6, 0))
        ttk.Label(row, text="DATE 欄位格式：").pack(side="left")
        ttk.Combobox(row, textvariable=self.v_date, values=DATE_FORMATS, width=24).pack(side="left")
        ttk.Label(row, text="（可自行輸入，支援 YYYY MM DD HH24 MI SS）", foreground="#555").pack(side="left", padx=6)

        g3 = ttk.LabelFrame(self, text="輸出模式（大量資料）", padding=8)
        g3.pack(fill="x", pady=(10, 0))
        ttk.Label(g3, text="模式：").grid(row=0, column=0, sticky="w")
        ttk.Combobox(g3, textvariable=self.v_mode, values=list(OUTPUT_MODES.values()),
                     state="readonly", width=38).grid(row=0, column=1, columnspan=3, sticky="w")
        ttk.Label(g3, text="自動模式門檻（筆）：").grid(row=1, column=0, sticky="w", pady=3)
        ttk.Spinbox(g3, textvariable=self.v_threshold, from_=THRESHOLD_RANGE[0], to=THRESHOLD_RANGE[1],
                    increment=50, width=10).grid(row=1, column=1, sticky="w")
        ttk.Label(g3, text="每段最大位元組：").grid(row=1, column=2, sticky="e", padx=(16, 0))
        ttk.Spinbox(g3, textvariable=self.v_chunk, from_=CHUNK_BYTES_RANGE[0], to=CHUNK_BYTES_RANGE[1],
                    increment=100, width=8).grid(row=1, column=3, sticky="w", padx=4)
        ttk.Label(g3, text="每區塊最多列數：").grid(row=2, column=0, sticky="w", pady=3)
        ttk.Spinbox(g3, textvariable=self.v_rpb, from_=ROWS_PER_BLOCK_RANGE[0], to=ROWS_PER_BLOCK_RANGE[1],
                    increment=100, width=10).grid(row=2, column=1, sticky="w")
        ttk.Label(g3, text="每區塊最大位元組：").grid(row=2, column=2, sticky="e", padx=(16, 0))
        ttk.Spinbox(g3, textvariable=self.v_bb, from_=BLOCK_BYTES_RANGE[0], to=BLOCK_BYTES_RANGE[1],
                    increment=50000, width=10).grid(row=2, column=3, sticky="w", padx=4)
        ttk.Checkbutton(g3, text="JSON_TABLE 加 ERROR ON ERROR（欄寬不足或型態不符時報錯，不會靜默變成 NULL）",
                        variable=self.v_err).grid(row=3, column=0, columnspan=4, sticky="w", pady=(6, 0))
        ttk.Checkbutton(g3, text="CTE 加 /*+ MATERIALIZE */（主查詢多次引用同一張表時使用）",
                        variable=self.v_mat).grid(row=4, column=0, columnspan=4, sticky="w")
        ttk.Label(g3, text="每段預設 2000 位元組：低於 Oracle 字串常值 4000 位元組上限，單行也不會超過 SQL*Plus 的 2499 字元限制。",
                  foreground="#555").grid(row=5, column=0, columnspan=4, sticky="w", pady=(4, 0))

        g2 = ttk.LabelFrame(self, text="輸出", padding=8)
        g2.pack(fill="x", pady=10)
        ttk.Label(g2, text="檔案編碼：").grid(row=0, column=0, sticky="w")
        ttk.Combobox(g2, textvariable=self.v_enc, values=list(ENCODINGS), state="readonly", width=16).grid(row=0, column=1, sticky="w")
        ttk.Label(g2, text="輸出資料夾：").grid(row=1, column=0, sticky="w", pady=4)
        ttk.Entry(g2, textvariable=self.v_outdir, width=60).grid(row=1, column=1, sticky="we", pady=4)
        ttk.Button(g2, text="瀏覽…", command=self._browse).grid(row=1, column=2, padx=4)
        ttk.Label(g2, text="空白 = 與 Excel 檔同資料夾", foreground="#555").grid(row=2, column=1, sticky="w")
        ttk.Label(g2, text="合併檔名：").grid(row=3, column=0, sticky="w", pady=4)
        ttk.Entry(g2, textvariable=self.v_merged, width=30).grid(row=3, column=1, sticky="w", pady=4)
        ttk.Checkbutton(g2, text="每張表另外輸出「表名.txt」", variable=self.v_indiv).grid(row=4, column=1, sticky="w")
        g2.columnconfigure(1, weight=1)

        ttk.Button(self, text="還原預設值", command=self.reset).pack(anchor="w")
        for v in (self.v_header, self.v_mode, self.v_threshold):
            v.trace_add("write", lambda *_: app.tab_source.refresh())

    @staticmethod
    def _enc_label(enc: str) -> str:
        for label, code in ENCODINGS.items():
            if code == enc:
                return label
        return next(iter(ENCODINGS))

    def _browse(self):
        p = filedialog.askdirectory(title="選擇輸出資料夾")
        if p:
            self.v_outdir.set(p)

    def get_options(self) -> Options:
        d = Options()
        mode_val = next((k for k, v in OUTPUT_MODES.items() if v == self.v_mode.get()), "auto")
        return Options(
            union_all=self.v_union_all.get(), header_row=self.v_header.get(),
            quote_ident=self.v_quote.get(), append_main_select=self.v_main.get(),
            write_individual=self.v_indiv.get(),
            encoding=ENCODINGS.get(self.v_enc.get(), "cp950"),
            date_format=self.v_date.get().strip(), output_dir=self.v_outdir.get().strip(),
            merged_file_name=self.v_merged.get().strip() or "合併WITH指令.txt",
            output_mode=mode_val,
            auto_threshold_rows=_int(self.v_threshold, d.auto_threshold_rows, THRESHOLD_RANGE),
            chunk_bytes=_int(self.v_chunk, d.chunk_bytes, CHUNK_BYTES_RANGE),
            rows_per_block=_int(self.v_rpb, d.rows_per_block, ROWS_PER_BLOCK_RANGE),
            block_bytes=_int(self.v_bb, d.block_bytes, BLOCK_BYTES_RANGE),
            json_error_on_error=self.v_err.get(), materialize=self.v_mat.get())

    def reset(self):
        d = Options()
        self.v_union_all.set(d.union_all); self.v_header.set(d.header_row)
        self.v_quote.set(d.quote_ident); self.v_main.set(d.append_main_select)
        self.v_indiv.set(d.write_individual); self.v_enc.set(self._enc_label(d.encoding))
        self.v_date.set(d.date_format); self.v_outdir.set(d.output_dir); self.v_merged.set(d.merged_file_name)
        self.v_mode.set(OUTPUT_MODES[d.output_mode]); self.v_threshold.set(str(d.auto_threshold_rows))
        self.v_chunk.set(str(d.chunk_bytes)); self.v_rpb.set(str(d.rows_per_block)); self.v_bb.set(str(d.block_bytes))
        self.v_err.set(d.json_error_on_error); self.v_mat.set(d.materialize)
