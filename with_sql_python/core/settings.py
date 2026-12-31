# -*- coding: utf-8 -*-
"""記住上次的設定（config.json，放在程式資料夾）。"""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field, fields

from .models import Options


def _base_dir() -> str:
    """程式資料夾。

    以 PyInstaller 封裝後，__file__ 會指向暫存解壓目錄（隨程式結束消失），
    所以改用執行檔所在資料夾，讓 config.json 能持久保存。
    """
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


CONFIG_PATH = os.path.join(_base_dir(), "config.json")


@dataclass
class AppSettings:
    last_file: str = ""
    geometry: str = "1100x760"
    options: Options = field(default_factory=Options)


def load_settings(path: str = CONFIG_PATH) -> AppSettings:
    s = AppSettings()
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return s
    s.last_file = str(data.get("last_file", ""))
    s.geometry = str(data.get("geometry", s.geometry))
    names = {f.name for f in fields(Options)}
    for k, v in (data.get("options") or {}).items():
        default = getattr(s.options, k, None)
        if k in names and type(v) is type(default):
            setattr(s.options, k, v)
    return s


def save_settings(s: AppSettings, path: str = CONFIG_PATH) -> None:
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(asdict(s), f, ensure_ascii=False, indent=2)
    except OSError:
        pass
