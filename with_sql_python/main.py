# -*- coding: utf-8 -*-
"""WITH 指令組成工具（Python 版）
執行方式：python main.py
需要套件：openpyxl（tkinter 為 Python 內建）
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from gui.app import main  # noqa: E402

if __name__ == "__main__":
    main()
