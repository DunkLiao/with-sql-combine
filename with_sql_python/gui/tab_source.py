# -*- coding: utf-8 -*-
"""頁籤 1：資料來源。"""
from __future__ import annotations

from tkinter import filedialog, ttk

from core.models import MODE_JSON
from core.sql_builder import decide_mode

CHECK, UNCHECK = "☑", "☐"


class SourceTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=10)
        self.app = app

        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Label(top, text="Excel 檔案：").pack(side="left")
        ttk.Entry(top, textvariable=app.excel_path).pack(side="left", fill="x", expand=True, padx=4)
        ttk.Button(top, text="瀏覽…", command=self.browse).pack(side="left", padx=2)
        ttk.Button(top, text="讀取", command=app.load_excel).pack(side="left", padx=2)

        ttk.Label(self, text="勾選要產生的資料表（點「產生」欄切換）。工作頁名稱填 .csv 檔名時，改讀同資料夾的 CSV"
                             "（數萬列以上建議用 CSV，讀取速度快很多）。",
                  foreground="#555").pack(anchor="w", pady=(8, 4))

        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True)
        cols = ("use", "table", "source", "ncol", "nrow", "mode", "status")
        self.tree = ttk.Treeview(frame, columns=cols, show="headings", selectmode="browse")
        for c, text, w, anchor in [("use", "產生", 50, "center"), ("table", "資料表名稱", 210, "w"),
                                   ("source", "對照工作頁／CSV", 200, "w"), ("ncol", "欄位數", 60, "e"),
                                   ("nrow", "資料筆數", 80, "e"), ("mode", "預計輸出", 90, "center"),
                                   ("status", "狀態", 260, "w")]:
            self.tree.heading(c, text=text)
            self.tree.column(c, width=w, anchor=anchor, stretch=(c == "status"))
        vs = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vs.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        self.tree.tag_configure("bad", foreground="#B00020")
        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<space>", self._on_space)

        btns = ttk.Frame(self)
        btns.pack(fill="x", pady=(6, 0))
        ttk.Button(btns, text="全選", command=lambda: self._set_all(True)).pack(side="left")
        ttk.Button(btns, text="全不選", command=lambda: self._set_all(False)).pack(side="left", padx=4)
        self.summary = ttk.Label(btns, text="")
        self.summary.pack(side="right")

    def browse(self):
        p = filedialog.askopenfilename(
            title="選擇 WITH指令組成工具 Excel",
            filetypes=[("Excel 檔", "*.xlsm *.xlsx"), ("所有檔案", "*.*")])
        if p:
            self.app.excel_path.set(p)
            self.app.load_excel()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        opt = self.app.collect_options()
        for i, t in enumerate(self.app.tables):
            nrow = max(len(t.raw_rows) - (1 if opt.header_row and t.raw_rows else 0), 0)
            if t.load_error:
                status, tag = t.load_error, "bad"
            elif not t.columns:
                status, tag = "表格設定中沒有欄位", "bad"
            elif nrow == 0:
                status, tag = "沒有資料列", "bad"
            else:
                status, tag = "可產生", ""
            mode = ""
            if tag == "":
                mode = "JSON_TABLE" if decide_mode(nrow, opt) == MODE_JSON else "逐筆 DUAL"
            self.tree.insert("", "end", iid=str(i), tags=(tag,), values=(
                CHECK if t.enabled else UNCHECK, t.table_name, t.source_name,
                len(t.columns), "" if t.load_error else f"{nrow:,}", mode, status))
        n = len(self.app.tables)
        k = sum(1 for t in self.app.tables if t.enabled)
        self.summary.configure(text=f"共 {n} 張表，已勾選 {k} 張")

    def _toggle(self, iid):
        t = self.app.tables[int(iid)]
        t.enabled = not t.enabled
        self.refresh()
        self.tree.selection_set(iid)

    def _on_click(self, e):
        if self.tree.identify("region", e.x, e.y) != "cell":
            return
        if self.tree.identify_column(e.x) == "#1":
            iid = self.tree.identify_row(e.y)
            if iid:
                self._toggle(iid)
                return "break"

    def _on_space(self, _e):
        sel = self.tree.selection()
        if sel:
            self._toggle(sel[0])

    def _set_all(self, flag: bool):
        for t in self.app.tables:
            t.enabled = flag
        self.refresh()
