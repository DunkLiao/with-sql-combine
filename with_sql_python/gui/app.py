# -*- coding: utf-8 -*-
"""主視窗。"""
from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
import traceback
from tkinter import font as tkfont
from tkinter import messagebox, ttk

from core.excel_reader import ToolFormatError, load_tool_workbook, save_config_to_workbook
from core.settings import load_settings, save_settings
from core.sql_builder import generate_all
from core.writer import resolve_output_dir, write_outputs
from gui.tab_columns import ColumnsTab
from gui.tab_options import OptionsTab
from gui.tab_preview import PreviewTab
from gui.tab_source import SourceTab

WINE, GOLD = "#7B1E2B", "#D4AF37"


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.settings = load_settings()
        self.title("WITH 指令組成工具（Python 版）")
        self.geometry(self.settings.geometry)
        self.minsize(900, 640)
        self._set_icon()
        self._setup_style()

        self.excel_path = tk.StringVar(value=self.settings.last_file)
        self.tables = []
        self.config_map = {}
        self.load_issues = []
        self.result = None
        self.busy = False
        self.config_dirty = False

        head = tk.Frame(self, bg=WINE)
        head.pack(fill="x")
        tk.Label(head, text="WITH 指令組成工具", bg=WINE, fg=GOLD,
                 font=(self._family, 14, "bold"), padx=12, pady=6).pack(side="left")
        tk.Label(head, text="Excel 資料 → Oracle WITH 測試資料", bg=WINE, fg="white",
                 font=(self._family, 10)).pack(side="left")

        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=6, pady=6)
        self.tab_source = SourceTab(nb, self)
        self.tab_columns = ColumnsTab(nb, self)
        self.tab_options = OptionsTab(nb, self, self.settings.options)
        self.tab_preview = PreviewTab(nb, self)
        nb.add(self.tab_source, text=" ① 資料來源 ")
        nb.add(self.tab_columns, text=" ② 欄位設定 ")
        nb.add(self.tab_options, text=" ③ 產生選項 ")
        nb.add(self.tab_preview, text=" ④ 預覽與輸出 ")
        self.notebook = nb

        sb = ttk.Frame(self, padding=(8, 2))
        sb.pack(fill="x", side="bottom")
        self.status = ttk.Label(sb, text="請選擇 Excel 檔")
        self.status.pack(side="left")
        self.progress = ttk.Progressbar(sb, mode="indeterminate", length=160)
        self.progress.pack(side="right")

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        if self.settings.last_file and os.path.isfile(self.settings.last_file):
            self.after(200, self.load_excel)

    # ------------------------------------------------------------ 外觀
    def _set_icon(self):
        """設定視窗圖示（標題列左上角／工作列）。

        以 PyInstaller 單檔封裝後，app.ico 會解壓到 sys._MEIPASS，
        開發時則在專案根目錄。
        """
        if not sys.platform.startswith("win"):
            return
        base = getattr(sys, "_MEIPASS", None) or \
            os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        ico = os.path.join(base, "app.ico")
        if os.path.isfile(ico):
            try:
                self.iconbitmap(default=ico)
            except tk.TclError:
                pass

    def _setup_style(self):
        style = ttk.Style(self)
        if sys.platform.startswith("win") and "vista" in style.theme_names():
            style.theme_use("vista")
        elif "clam" in style.theme_names():
            style.theme_use("clam")
        self._family = "Microsoft JhengHei UI" if sys.platform.startswith("win") else "TkDefaultFont"
        if sys.platform.startswith("win"):
            for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
                try:
                    tkfont.nametofont(name).configure(family=self._family, size=10)
                except tk.TclError:
                    pass
        style.configure("Treeview", rowheight=24)

    # ------------------------------------------------------------ 共用
    def set_status(self, text: str):
        self.status.configure(text=text)

    def collect_options(self):
        return self.tab_options.get_options()

    def run_bg(self, work, done, msg: str):
        """在背景執行 work()，完成後在主執行緒呼叫 done(結果)。"""
        if self.busy:
            return
        self.busy = True
        self.set_status(msg)
        self.progress.start(12)
        q: "queue.Queue" = queue.Queue()

        def target():
            try:
                q.put((True, work()))
            except Exception as e:   # noqa: BLE001
                q.put((False, (e, traceback.format_exc())))

        threading.Thread(target=target, daemon=True).start()

        def poll():
            try:
                ok, val = q.get_nowait()
            except queue.Empty:
                self.after(100, poll)
                return
            self.busy = False
            self.progress.stop()
            if ok:
                done(val)
            else:
                err, tb = val
                self.set_status("執行失敗")
                if isinstance(err, (ToolFormatError, PermissionError)):
                    messagebox.showerror("錯誤", str(err), parent=self)
                else:
                    messagebox.showerror("錯誤", f"{err}\n\n{tb[-1500:]}", parent=self)
        self.after(100, poll)

    # ------------------------------------------------------------ 動作
    def load_excel(self):
        path = self.excel_path.get().strip().strip('"')
        if not path:
            messagebox.showinfo("讀取", "請先選擇 Excel 檔。", parent=self)
            return
        if self.config_dirty and not messagebox.askyesno(
                "讀取", "欄位設定有修改尚未存回 Excel，重新讀取會放棄這些修改，確定嗎？", parent=self):
            return

        def done(val):
            self.tables, self.config_map, self.load_issues = val
            self.config_dirty = False
            self.result = None
            self.settings.last_file = path
            self.tab_source.refresh()
            self.tab_columns.reload_tables()
            self.set_status(f"已讀取 {os.path.basename(path)}：{len(self.tables)} 張表"
                            + (f"，設定有 {len(self.load_issues)} 項提醒（見④檢查結果）" if self.load_issues else ""))
        self.run_bg(lambda: load_tool_workbook(path), done, "讀取 Excel 中…（資料量大時需要一些時間）")

    def _enabled_tables(self):
        tables = [t for t in self.tables if t.enabled]
        if not tables:
            messagebox.showinfo("產生", "沒有勾選任何資料表。", parent=self)
        return tables

    def check(self):
        if not self._enabled_tables():
            return
        opt = self.collect_options()

        def done(res):
            self.result = res
            self.tab_preview.show_result(res, self.load_issues)
            self.notebook.select(self.tab_preview)
            self.set_status("檢查完成")
        self.run_bg(lambda: generate_all(self.tables, opt), done, "檢查中…")

    def generate(self):
        if not self._enabled_tables():
            return
        opt = self.collect_options()
        out_dir = resolve_output_dir(opt, self.excel_path.get())

        def after_build(res):
            self.result = res
            self.tab_preview.show_result(res, self.load_issues)
            self.notebook.select(self.tab_preview)
            if not res.ok_tables:
                self.set_status("沒有可輸出的資料表")
                messagebox.showerror("產生", "所有勾選的資料表都有錯誤，請看下方「檢查結果」。", parent=self)
                return
            if res.failed_tables and not messagebox.askyesno(
                    "產生", f"有 {len(res.failed_tables)} 張表有錯誤：\n{'、'.join(res.failed_tables)}\n\n"
                            f"要只輸出成功的 {len(res.ok_tables)} 張表嗎？", parent=self):
                self.set_status("已取消輸出")
                return

            def after_write(paths):
                self.settings.options = opt
                save_settings(self._snapshot())
                self.set_status(f"已輸出 {len(paths)} 個檔案到 {out_dir}")
                messagebox.showinfo("產生完成", f"已輸出 {len(paths)} 個檔案：\n\n"
                                    + "\n".join(os.path.basename(p) for p in paths[:20])
                                    + ("\n…" if len(paths) > 20 else "")
                                    + f"\n\n資料夾：{out_dir}", parent=self)
            self.run_bg(lambda: write_outputs(res, opt, out_dir), after_write, "寫出檔案中…")
        self.run_bg(lambda: generate_all(self.tables, opt), after_build, "產生 SQL 中…")

    def save_config(self):
        path = self.excel_path.get().strip()
        if not self.tables or not path:
            messagebox.showinfo("存回", "請先讀取 Excel 檔。", parent=self)
            return
        if not messagebox.askyesno(
                "存回 Excel",
                "將覆寫「表格設定」工作頁，寫入前會自動備份原檔。\n\n"
                "注意：請先在 Excel 關閉此檔；openpyxl 存檔後，按鈕等表單控制項可能消失"
                "（巨集程式碼會保留）。\n\n確定要存回嗎？", parent=self):
            return

        def done(backup):
            self.config_dirty = False
            self.set_status(f"已存回「表格設定」，備份：{os.path.basename(backup)}")
            messagebox.showinfo("存回 Excel", f"已存回。\n備份檔：{backup}", parent=self)
        self.run_bg(lambda: save_config_to_workbook(path, self.config_map), done, "存回 Excel 中…")

    def open_output_dir(self):
        d = resolve_output_dir(self.collect_options(), self.excel_path.get())
        if not os.path.isdir(d):
            messagebox.showinfo("開啟資料夾", f"資料夾不存在：{d}", parent=self)
            return
        if sys.platform.startswith("win"):
            os.startfile(d)   # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", d])

    def _snapshot(self):
        self.settings.geometry = self.geometry()
        self.settings.last_file = self.excel_path.get().strip()
        return self.settings

    def on_close(self):
        if self.busy and not messagebox.askyesno("離開", "仍在處理中，確定要離開嗎？", parent=self):
            return
        if self.config_dirty and not messagebox.askyesno(
                "離開", "欄位設定有修改尚未存回 Excel，確定要離開嗎？", parent=self):
            return
        self.settings.options = self.collect_options()
        save_settings(self._snapshot())
        self.destroy()


def main():
    App().mainloop()
