# -*- coding: utf-8 -*-
"""頁籤 2：欄位設定。"""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from core.models import VALID_TYPES, ColumnSpec


class ColumnsTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master, padding=10)
        self.app = app

        top = ttk.Frame(self)
        top.pack(fill="x")
        ttk.Label(top, text="資料表：").pack(side="left")
        self.table_var = tk.StringVar()
        self.cbo = ttk.Combobox(top, textvariable=self.table_var, state="readonly", width=40)
        self.cbo.pack(side="left", padx=4)
        self.cbo.bind("<<ComboboxSelected>>", lambda _e: self.refresh())
        ttk.Button(top, text="存回 Excel「表格設定」", command=app.save_config).pack(side="right")

        frame = ttk.Frame(self)
        frame.pack(fill="both", expand=True, pady=6)
        self.tree = ttk.Treeview(frame, columns=("no", "name", "type"), show="headings", selectmode="browse")
        for c, text, w, anchor in [("no", "序號", 60, "e"), ("name", "欄位名稱", 360, "w"), ("type", "型態", 120, "center")]:
            self.tree.heading(c, text=text)
            self.tree.column(c, width=w, anchor=anchor, stretch=(c == "name"))
        vs = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vs.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vs.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        edit = ttk.LabelFrame(self, text="編輯欄位", padding=8)
        edit.pack(fill="x")
        ttk.Label(edit, text="欄位名稱").grid(row=0, column=0, sticky="w")
        self.name_var = tk.StringVar()
        ttk.Entry(edit, textvariable=self.name_var, width=36).grid(row=0, column=1, padx=4, sticky="w")
        ttk.Label(edit, text="型態").grid(row=0, column=2, sticky="w", padx=(10, 0))
        self.type_var = tk.StringVar(value="TEXT")
        ttk.Combobox(edit, textvariable=self.type_var, values=VALID_TYPES, state="readonly", width=10).grid(row=0, column=3, padx=4)
        b = ttk.Frame(edit)
        b.grid(row=1, column=0, columnspan=4, sticky="w", pady=(8, 0))
        for text, cmd in [("更新選取欄位", self.update_selected), ("新增到最後", self.add_column),
                          ("刪除", self.delete_column), ("上移", lambda: self.move(-1)),
                          ("下移", lambda: self.move(1)), ("從資料頁標題帶入", self.from_header)]:
            ttk.Button(b, text=text, command=cmd).pack(side="left", padx=(0, 4))
        ttk.Label(self, text="NUMBER：數字；TEXT：文字；DATE：日期（依「產生選項」的格式轉成 TO_DATE）。欄位依順序對應資料頁的第 1、2、3… 欄。",
                  foreground="#555").pack(anchor="w", pady=(6, 0))

    # ------------------------------------------------------------
    def reload_tables(self):
        names = [t.table_name for t in self.app.tables]
        self.cbo["values"] = names
        if self.table_var.get() not in names:
            self.table_var.set(names[0] if names else "")
        self.refresh()

    def current_table(self):
        for t in self.app.tables:
            if t.table_name == self.table_var.get():
                return t
        return None

    def refresh(self, select: int = -1):
        self.tree.delete(*self.tree.get_children())
        t = self.current_table()
        if not t:
            return
        for i, c in enumerate(t.columns):
            self.tree.insert("", "end", iid=str(i), values=(i + 1, c.name, c.type))
        if 0 <= select < len(t.columns):
            self.tree.selection_set(str(select))
            self.tree.see(str(select))

    def _selected_index(self) -> int:
        sel = self.tree.selection()
        return int(sel[0]) if sel else -1

    def _on_select(self, _e=None):
        t, i = self.current_table(), self._selected_index()
        if t and 0 <= i < len(t.columns):
            self.name_var.set(t.columns[i].name)
            self.type_var.set(t.columns[i].type)

    def _changed(self, select: int):
        self.app.config_dirty = True
        self.refresh(select)
        self.app.tab_source.refresh()

    def _input(self):
        name = self.name_var.get().strip().upper()
        if not name:
            messagebox.showwarning("欄位設定", "請輸入欄位名稱。", parent=self)
            return None
        return ColumnSpec(name, self.type_var.get() or "TEXT")

    def update_selected(self):
        t, i = self.current_table(), self._selected_index()
        if not t or i < 0:
            messagebox.showinfo("欄位設定", "請先在清單選取要更新的欄位。", parent=self)
            return
        c = self._input()
        if c:
            t.columns[i] = c
            self._changed(i)

    def add_column(self):
        t = self.current_table()
        c = self._input() if t else None
        if c:
            t.columns.append(c)
            self._changed(len(t.columns) - 1)

    def delete_column(self):
        t, i = self.current_table(), self._selected_index()
        if t and i >= 0:
            del t.columns[i]
            self._changed(min(i, len(t.columns) - 1))

    def move(self, step: int):
        t, i = self.current_table(), self._selected_index()
        j = i + step
        if t and i >= 0 and 0 <= j < len(t.columns):
            t.columns[i], t.columns[j] = t.columns[j], t.columns[i]
            self._changed(j)

    def from_header(self):
        t = self.current_table()
        if not t or not t.raw_rows:
            messagebox.showinfo("欄位設定", "此資料表沒有可讀取的資料頁內容。", parent=self)
            return
        header = [str(v).strip().upper() for v in t.raw_rows[0][1] if v is not None and str(v).strip()]
        if not header:
            return
        if t.columns and not messagebox.askyesno(
                "欄位設定", f"將以第 1 列標題取代現有 {len(t.columns)} 個欄位（型態預設 TEXT），確定嗎？", parent=self):
            return
        t.columns[:] = [ColumnSpec(h, "TEXT") for h in header]   # 原地替換，保持與設定表同一份清單
        self._changed(0)
