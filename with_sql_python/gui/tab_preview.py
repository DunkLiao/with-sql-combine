# -*- coding: utf-8 -*-
"""頁籤 4：預覽與輸出。"""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from core.models import LEVEL_ERROR, LEVEL_INFO, LEVEL_WARN

MERGED_LABEL = "（合併指令）"
PREVIEW_LIMIT = 300_000   # 預覽最多顯示的字元數；複製與輸出檔仍為完整內容


class PreviewTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=10)
        self.app = app

        bar = ttk.Frame(self)
        bar.pack(fill="x")
        ttk.Button(bar, text="檢查並預覽", command=app.check).pack(side="left")
        ttk.Button(bar, text="產生並輸出檔案", command=app.generate).pack(side="left", padx=4)
        ttk.Button(bar, text="複製 SQL", command=self.copy).pack(side="left")
        ttk.Button(bar, text="開啟輸出資料夾", command=app.open_output_dir).pack(side="left", padx=4)
        ttk.Label(bar, text="預覽：").pack(side="left", padx=(16, 0))
        self.view_var = tk.StringVar(value=MERGED_LABEL)
        self.view_cbo = ttk.Combobox(bar, textvariable=self.view_var, state="readonly", width=34)
        self.view_cbo.pack(side="left")
        self.view_cbo.bind("<<ComboboxSelected>>", lambda _e: self.show_sql())

        pw = ttk.PanedWindow(self, orient="vertical")
        pw.pack(fill="both", expand=True, pady=6)

        tf = ttk.Frame(pw)
        self.text = tk.Text(tf, wrap="none", font=("Consolas", 10), undo=False)
        ys = ttk.Scrollbar(tf, orient="vertical", command=self.text.yview)
        xs = ttk.Scrollbar(tf, orient="horizontal", command=self.text.xview)
        self.text.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.text.grid(row=0, column=0, sticky="nsew")
        ys.grid(row=0, column=1, sticky="ns")
        xs.grid(row=1, column=0, sticky="ew")
        tf.rowconfigure(0, weight=1)
        tf.columnconfigure(0, weight=1)
        pw.add(tf, weight=3)

        lf = ttk.LabelFrame(pw, text="檢查結果", padding=4)
        self.issues = ttk.Treeview(lf, columns=("level", "table", "cell", "msg"), show="headings", height=7)
        for c, text, w in [("level", "等級", 60), ("table", "資料表", 200), ("cell", "位置", 110), ("msg", "說明", 560)]:
            self.issues.heading(c, text=text)
            self.issues.column(c, width=w, stretch=(c == "msg"))
        iv = ttk.Scrollbar(lf, orient="vertical", command=self.issues.yview)
        self.issues.configure(yscrollcommand=iv.set)
        self.issues.pack(side="left", fill="both", expand=True)
        iv.pack(side="right", fill="y")
        self.issues.tag_configure(LEVEL_ERROR, foreground="#B00020")
        self.issues.tag_configure(LEVEL_WARN, foreground="#B26A00")
        self.issues.tag_configure(LEVEL_INFO, foreground="#444")
        pw.add(lf, weight=1)

        self.summary = ttk.Label(self, text="尚未檢查")
        self.summary.pack(anchor="w")

    # ------------------------------------------------------------
    MAX_ISSUE_ROWS = 2000     # 檢查結果清單最多顯示列數，避免大量警告拖慢畫面

    def show_result(self, res, extra_issues=()):
        self.issues.delete(*self.issues.get_children())
        all_issues = list(extra_issues) + list(res.issues)
        # 錯誤與警告優先顯示，提示放後面
        order = {LEVEL_ERROR: 0, LEVEL_WARN: 1, LEVEL_INFO: 2}
        all_issues.sort(key=lambda i: order.get(i.level, 3))
        for i in all_issues[:self.MAX_ISSUE_ROWS]:
            self.issues.insert("", "end", values=(i.level, i.table, i.cell, i.message), tags=(i.level,))
        if len(all_issues) > self.MAX_ISSUE_ROWS:
            self.issues.insert("", "end", values=(LEVEL_INFO, "", "", f"…另有 {len(all_issues) - self.MAX_ISSUE_ROWS:,} 項未顯示"),
                               tags=(LEVEL_INFO,))
        self.view_cbo["values"] = [MERGED_LABEL] + res.ok_tables
        if self.view_var.get() not in self.view_cbo["values"]:
            self.view_var.set(MERGED_LABEL)
        self.show_sql()
        n_err = sum(1 for i in res.issues if i.level == LEVEL_ERROR)
        n_warn = sum(1 for i in res.issues if i.level == LEVEL_WARN)
        rows = sum(res.row_counts.values())
        self.summary.configure(
            text=f"成功 {len(res.ok_tables)} 張（共 {rows:,} 筆）、失敗 {len(res.failed_tables)} 張；"
                 f"錯誤 {n_err:,} 項、警告 {n_warn:,} 項；合併 SQL 約 {len(res.merged) / 1e6:.2f} MB")

    def current_sql(self) -> str:
        res = self.app.result
        if not res:
            return ""
        v = self.view_var.get()
        return res.merged if v == MERGED_LABEL else res.individual.get(v, "")

    def show_sql(self):
        sql = self.current_sql()
        self.text.delete("1.0", "end")
        if len(sql) > PREVIEW_LIMIT:
            self.text.insert("1.0", sql[:PREVIEW_LIMIT] + f"\n\n-- …（預覽只顯示前 {PREVIEW_LIMIT:,} 字，輸出檔與複製內容為完整 SQL）")
        else:
            self.text.insert("1.0", sql)

    def copy(self):
        sql = self.current_sql()
        if sql:
            self.app.clipboard_clear()
            self.app.clipboard_append(sql)
            self.app.set_status(f"已複製 {len(sql):,} 字到剪貼簿")
        else:
            self.app.set_status("沒有可複製的 SQL，請先按「檢查並預覽」")
