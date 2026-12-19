#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mswb_gui.py — MSWB 存档工具 图形界面
====================================
把 mswb.py 的能力包成窗口：概览 / 使用指引 / 备份恢复 / 本地库解析 / 白板文件 / 迁移包。
界面文案与使用指引由 mswb_i18n.py 提供，支持简体中文与 English，可在窗口右上角切换。
依赖：Python 3.8+ 自带 tkinter，无第三方包。
"""

import json
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import zipfile
from tkinter import ttk, filedialog, messagebox

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mswb  # noqa: E402
import mswb_i18n as i18n  # noqa: E402

FONT = ("Microsoft YaHei UI", 9)
FONT_B = ("Microsoft YaHei UI", 9, "bold")
FONT_T = ("Microsoft YaHei UI", 15, "bold")
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def T(key, **kw):
    return i18n.T(key, **kw)


def _ack_path():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "MSWB-ArchiveTool", "disclaimer-ack.txt")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(T("app.title") + " v" + mswb.VERSION)
        self.geometry("1010x855")
        self.minsize(920, 700)
        try:
            self.iconbitmap(default="")
        except Exception:
            pass
        self.q = queue.Queue()
        self.busy = False
        self.stores = []
        self.files = []
        self.export_dir = None
        self._guide_topics = []
        self._guide_sel = None
        self._guide_action = None
        self.guide_state_txt = None
        self.guide_list = None
        self.guide_text = None
        self._style()
        self._layout()
        self.refresh_sources()
        self.after(120, self.refresh_quick)
        self.after(80, self._poll)
        self.after(260, self._ask_disclaimer)

    def _ask_disclaimer(self):
        """首次启动时展示免责声明；确认后不再提示。"""
        p = _ack_path()
        if os.path.isfile(p):
            return
        messagebox.showinfo(T("disclaimer.title"), i18n.disclaimer_text())
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as f:
                f.write("acknowledged " + time.strftime("%Y-%m-%d %H:%M:%S") + "\n")
        except OSError:
            pass

    # ---------------- 外观 ----------------
    def _style(self):
        st = ttk.Style(self)
        for theme in ("vista", "winnative", "clam"):
            if theme in st.theme_names():
                st.theme_use(theme)
                break
        st.configure(".", font=FONT)
        st.configure("Treeview", rowheight=26, font=FONT)
        st.configure("Treeview.Heading", font=FONT_B)
        st.configure("TNotebook.Tab", padding=(14, 8), font=FONT)
        st.configure("TButton", padding=(10, 5))
        st.configure("Accent.TButton", padding=(12, 6), font=FONT_B)
        st.configure("Title.TLabel", font=FONT_T)
        st.configure("Sub.TLabel", font=FONT)
        st.configure("Hint.TLabel", foreground="#5f6672")

    def _layout(self):
        head = tk.Frame(self, bg="#1f6feb", height=64)
        head.pack(fill="x")
        head.pack_propagate(False)
        tk.Label(head, text=T("app.title"), font=FONT_T, bg="#1f6feb", fg="#ffffff").pack(
            side="left", padx=18, pady=(10, 0), anchor="n")
        tk.Label(head, text=T("app.subtitle"), font=FONT, bg="#1f6feb", fg="#cfe0ff").pack(
            side="left", padx=(6, 0), pady=(16, 0), anchor="n")
        tk.Label(head, text="v" + mswb.VERSION, font=FONT, bg="#1f6feb",
                 fg="#cfe0ff").pack(side="right", padx=(0, 18))
        self.lang_var = tk.StringVar(value=i18n.lang_display(i18n.get_lang()))
        self.cb_lang = ttk.Combobox(head, textvariable=self.lang_var, state="readonly", width=10,
                                    values=[name for _code, name in i18n.LANGS], font=FONT)
        self.cb_lang.pack(side="right", padx=(0, 8))
        self.cb_lang.bind("<<ComboboxSelected>>", self._on_lang_change)
        tk.Label(head, text=T("lang.label"), font=FONT, bg="#1f6feb", fg="#cfe0ff").pack(
            side="right", padx=(0, 4))

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=10, pady=(8, 0))

        self.tab_quick = ttk.Frame(self.nb, padding=10)
        self.tab_guide = ttk.Frame(self.nb, padding=10)
        self.tab_backup = ttk.Frame(self.nb, padding=10)
        self.tab_merge = ttk.Frame(self.nb, padding=10)
        self.tab_store = ttk.Frame(self.nb, padding=10)
        self.tab_file = ttk.Frame(self.nb, padding=10)
        self.tab_conv = ttk.Frame(self.nb, padding=10)
        self.nb.add(self.tab_quick, text=T("tab.overview"))
        self.nb.add(self.tab_guide, text=T("tab.guide"))
        self.nb.add(self.tab_backup, text=T("tab.backup"))
        self.nb.add(self.tab_merge, text=T("tab.merge"))
        self.nb.add(self.tab_store, text=T("tab.store"))
        self.nb.add(self.tab_file, text=T("tab.file"))
        self.nb.add(self.tab_conv, text=T("tab.conv"))

        self._build_quick()
        self._build_guide()
        self._build_backup()
        self._build_merge()
        self._build_store()
        self._build_file()
        self._build_conv()

        self.bind_all("<Control-Tab>", self._next_tab)
        for _i in range(len(self.nb.tabs())):
            self.bind_all("<Alt-Key-%d>" % (_i + 1),
                          lambda e, i=_i: self.nb.select(i))
        self.nb.bind("<<NotebookTabChanged>>", self._on_tab_change)

        bottom = ttk.Frame(self, padding=(10, 6))
        bottom.pack(fill="both")
        logf = ttk.Frame(bottom)
        logf.pack(fill="both", expand=True)
        self.log = tk.Text(logf, height=9, wrap="word", font=("Consolas", 9),
                           bg="#0f1720", fg="#d7e3f4", insertbackground="#d7e3f4",
                           relief="flat", padx=10, pady=8)
        sb = ttk.Scrollbar(logf, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        self.log.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        st = ttk.Frame(self, padding=(10, 0, 10, 8))
        st.pack(fill="x")
        self.pct_lbl = ttk.Label(st, text="", style="Hint.TLabel", width=6, anchor="e")
        self.pct_lbl.pack(side="right")
        self.prog = ttk.Progressbar(st, mode="determinate", length=300, maximum=100,
                                    value=0)
        self.prog.pack(side="right", padx=(0, 8))
        self.status = ttk.Label(st, text=T("status.ready"), style="Hint.TLabel")
        self.status.pack(side="left")
        self._run_label = ""
        self._prog_mode = "determinate"

    def _on_lang_change(self, event=None):
        name = self.lang_var.get()
        code = next((c for c, n in i18n.LANGS if n == name), None)
        if not code or code == i18n.get_lang():
            return
        if self.busy:
            messagebox.showinfo(T("dlg.busy.title"), T("dlg.busy.msg"))
            self.lang_var.set(i18n.lang_display(i18n.get_lang()))
            return
        i18n.set_lang(code)
        i18n.save_lang(code)
        self._rebuild_ui()

    def _rebuild_ui(self):
        """切换语言后重建整个界面（保留当前页签）。"""
        try:
            cur = self.nb.index(self.nb.select())
        except Exception:  # noqa: BLE001
            cur = 0
        for w in self.winfo_children():
            w.destroy()
        self.stores = []
        self.files = []
        self.export_dir = None
        self._guide_topics = []
        self._guide_sel = None
        self._guide_action = None
        self.guide_state_txt = None
        self.guide_list = None
        self.guide_text = None
        self.title(T("app.title") + " v" + mswb.VERSION)
        self._style()
        self._layout()
        self.refresh_sources()
        self.refresh_quick()
        try:
            if 0 <= cur < len(self.nb.tabs()):
                self.nb.select(cur)
        except Exception:  # noqa: BLE001
            pass

    def _on_tab_change(self, event=None):
        try:
            if self.nb.select() == str(self.tab_guide) and not self.busy:
                self.after(10, self.refresh_quick)
        except Exception:  # noqa: BLE001
            pass

    # ---------------- 工具方法 ----------------
    def w(self, msg, tag=None):
        self.log.insert("end", msg + "\n", tag or ())
        self.log.see("end")

    def _next_tab(self, event=None):
        n = len(self.nb.tabs())
        cur = self.nb.index(self.nb.select())
        self.nb.select((cur + 1) % n)
        return "break"

    def run(self, fn, label="", done=None):
        if self.busy:
            messagebox.showinfo(T("dlg.busy.title"), T("dlg.busy.msg"))
            return
        self.busy = True
        self._run_label = label
        self._prog_mode = "indeterminate"
        self.status.configure(text=label)
        self.pct_lbl.configure(text="")
        try:
            self.prog.stop()
            self.prog.configure(mode="indeterminate", value=0)
            self.prog.start(12)
        except tk.TclError:
            pass
        self.w("── %s ──" % label)

        def logfn(m):
            self.q.put(("log", m))

        def rep(frac, stage, i, n):
            self.q.put(("prog", frac, stage, i, n))

        def work():
            try:
                with mswb.progress_reporter(rep):
                    r = fn(logfn)
                self.q.put(("done", r, done))
            except Exception as e:  # noqa: BLE001
                self.q.put(("err", "%s: %s" % (e.__class__.__name__, e)))

        threading.Thread(target=work, daemon=True).start()

    def _on_progress(self, frac, stage, i, n):
        pct = max(0, min(100, int(round(float(frac) * 100))))
        try:
            if self._prog_mode != "determinate":
                self.prog.stop()
                self.prog.configure(mode="determinate", maximum=100)
                self._prog_mode = "determinate"
            self.prog.configure(value=pct)
            self.pct_lbl.configure(text=T("prog.percent", pct=pct))
            stage_txt = ""
            if stage:
                key = "prog.stage." + str(stage)
                stage_txt = T(key, i=i, n=n)
                if stage_txt == key:
                    stage_txt = ""
            if stage_txt:
                self.status.configure(text=T("prog.status", label=self._run_label,
                                             stage=stage_txt, pct=pct))
            else:
                self.status.configure(text=T("prog.status", label=self._run_label,
                                             stage="", pct=pct))
        except tk.TclError:
            pass

    def _poll(self):
        try:
            while True:
                item = self.q.get_nowait()
                if item[0] == "log":
                    self.w("· " + str(item[1]))
                elif item[0] == "prog":
                    self._on_progress(item[1], item[2], item[3], item[4])
                elif item[0] == "done":
                    self.busy = False
                    self.prog.stop()
                    try:
                        self.prog.configure(mode="determinate", maximum=100, value=100)
                        self.pct_lbl.configure(text=T("prog.percent", pct=100))
                    except tk.TclError:
                        pass
                    self.status.configure(text=T("status.ready"))
                    if item[2]:
                        try:
                            item[2](item[1])
                        except Exception as e:  # noqa: BLE001
                            self.w(T("log.callback_error", err=e))
                elif item[0] == "err":
                    self.busy = False
                    self.prog.stop()
                    try:
                        self.prog.configure(mode="determinate", value=0)
                        self.pct_lbl.configure(text="")
                    except tk.TclError:
                        pass
                    self.status.configure(text=T("status.error"))
                    self.w("✗ " + item[1])
                    messagebox.showerror(T("dlg.error.title"), item[1])
        except queue.Empty:
            pass
        self.after(80, self._poll)

    # ---------------- ① 概览 ----------------
    def _build_quick(self):
        f = self.tab_quick
        tk.Label(f, text=T("ov.heading"), font=("Microsoft YaHei UI", 18, "bold"),
                 anchor="w").pack(fill="x")
        self.lbl_state = tk.Label(f, text=T("ov.state.checking"), font=FONT, fg="#3a4250",
                                  justify="left", anchor="w", wraplength=930)
        self.lbl_state.pack(fill="x", pady=(8, 4))

        arow = ttk.Frame(f)
        arow.pack(fill="x", pady=(0, 8))
        self.lbl_auto = ttk.Label(arow, text="", style="Hint.TLabel")
        self.lbl_auto.pack(side="left")
        ttk.Button(arow, text=T("auto.btn.settings"),
                   command=self._open_auto_settings).pack(side="right")

        grid = tk.Frame(f)
        grid.pack(fill="x")
        grid.columnconfigure(0, weight=1, uniform="q")
        grid.columnconfigure(1, weight=1, uniform="q")
        self._big_btn(grid, T("action.backup"), T("ov.b1.desc"),
                      self.quick_backup, 0, 0, "#1f6feb")
        self._big_btn(grid, T("action.restore"), T("ov.b2.desc"),
                      self.quick_restore, 0, 1, "#0b8f4d")
        self._big_btn(grid, T("action.pack"), T("ov.b3.desc"),
                      self.quick_pack, 1, 0, "#6a4bd8")
        self._big_btn(grid, T("action.import"), T("ov.b4.desc"),
                      self.quick_import, 1, 1, "#b8621b")
        self._big_btn(grid, T("action.rollback"), T("ov.b5.desc"),
                      self.quick_rollback, 2, 0, "#8a3b3b")
        self._big_btn(grid, T("action.mark"), T("ov.b6.desc"),
                      self.quick_mark, 2, 1, "#4a5568")
        self._big_btn(grid, T("action.merge"), T("ov.b7.desc"),
                      self.quick_merge, 3, 0, "#0e7490", colspan=2)

        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(14, 0))
        ttk.Button(bar, text=T("action.refresh"), command=self.refresh_quick).pack(side="left")
        ttk.Button(bar, text=T("ov.btn.open_dir"),
                   command=lambda: self._open(mswb.default_out_dir())).pack(side="left", padx=8)
        ttk.Button(bar, text=T("ov.btn.guide"),
                   command=self._open_guide).pack(side="left")
        ttk.Button(bar, text=T("ov.btn.about"),
                   command=self._show_about).pack(side="left", padx=8)
        ttk.Button(bar, text=T("action.doctor"),
                   command=self._show_doctor).pack(side="left")

        ttk.Label(f, text=T("ov.note1"), style="Hint.TLabel", wraplength=940,
                  justify="left").pack(anchor="w", pady=(14, 0))
        ttk.Label(f, text=T("ov.note2"), style="Hint.TLabel", wraplength=940,
                  justify="left").pack(anchor="w", pady=(4, 0))
        ttk.Label(f, text=T("ov.note3"), style="Hint.TLabel", wraplength=940,
                  justify="left").pack(anchor="w", pady=(6, 0))

    def _big_btn(self, parent, title, desc, cmd, r, c, color, colspan=1):
        box = tk.Frame(parent, bg=color, bd=0)
        box.grid(row=r, column=c, columnspan=colspan, padx=7, pady=6, sticky="nsew")
        b = tk.Button(box, text=title, font=("Microsoft YaHei UI", 14, "bold"),
                      bg=color, fg="#ffffff", activebackground=color, activeforeground="#ffffff",
                      relief="flat", bd=0, padx=18, pady=9, command=cmd, cursor="hand2")
        b.pack(fill="x")
        tk.Label(box, text=desc.replace("<br>", "\n"), font=FONT, bg=color, fg="#eef3ff",
                 justify="left", anchor="w", padx=18, pady=7).pack(fill="x")

    def _open(self, path):
        try:
            os.startfile(path)
        except Exception as e:  # noqa: BLE001
            messagebox.showinfo(T("dlg.open_failed.title"),
                                T("dlg.open_failed.msg", path=path, err=e))

    def _open_guide(self):
        try:
            self.nb.select(self.tab_guide)
            self.refresh_quick()
        except Exception:  # noqa: BLE001
            pass

    def _ensure_closed(self):
        """写入数据前确认白板应用已退出；应用在运行时询问是否立即关闭。"""
        if not whiteboard_running():
            return True
        if not messagebox.askyesno(T("close.title"), T("close.msg")):
            return False
        if not close_whiteboard():
            messagebox.showwarning(T("close.fail.title"), T("close.fail.msg"))
            return False
        return True

    def gather_state(self):
        stores = mswb.find_stores()
        baks = list_local_backups()
        rb = mswb.list_rollbacks()
        running = whiteboard_running()
        return {
            "store_count": len(stores),
            "store_size_text": mswb.human_size(sum(s["bytes"] for s in stores)),
            "backup_count": len(baks),
            "last_backup_ts": baks[0]["mtime"] if baks else 0,
            "last_backup_when": fmt_time(baks[0]["mtime"]) if baks else "",
            "last_backup_files": baks[0]["files"] if baks else 0,
            "last_backup_size_text": mswb.human_size(baks[0]["bytes"]) if baks else "",
            "rollback_count": len(rb),
            "last_rollback_when": rb[0]["when"][:16] if rb else "",
            "running": running,
        }

    def refresh_quick(self):
        facts = self.gather_state()
        diag = i18n.diagnose(facts)
        lines = list(diag["lines"])
        if diag["advice"]:
            first = diag["advice"][0]
            lines.append(T("state.advice", text=first["title"] + " — " + first["body"]))
        try:
            self.lbl_state.configure(text="\n".join(lines))
        except Exception:  # noqa: BLE001
            pass
        self._refresh_auto_row()
        self._render_guide_state(facts, diag)

    def _refresh_auto_row(self):
        if getattr(self, "lbl_auto", None) is None:
            return
        try:
            s = mswb.load_settings()
            txt = i18n.auto_row_text(s, task_registered=task_status())
            if s.get("auto_enabled") and s.get("last_auto"):
                txt += "　·　" + T("auto.last", when=s["last_auto"])
            self.lbl_auto.configure(text=txt)
        except Exception:  # noqa: BLE001
            pass

    def _open_auto_settings(self):
        """自动备份与保留数量设置（Windows 计划任务）。"""
        if self.busy:
            messagebox.showinfo(T("dlg.busy.title"), T("dlg.busy.msg"))
            return
        s = mswb.load_settings()
        top = tk.Toplevel(self)
        top.title(T("auto.dlg.title"))
        top.transient(self)
        top.grab_set()
        top.resizable(False, False)
        box = ttk.Frame(top, padding=(16, 12, 16, 12))
        box.pack(fill="both", expand=True)

        var_en = tk.BooleanVar(value=bool(s["auto_enabled"]))
        var_mode = tk.StringVar(value=s["schedule_mode"])
        var_time = tk.StringVar(value=s["schedule_time"])
        var_days = tk.StringVar(value=str(s["interval_days"]))
        var_weeks = tk.StringVar(value=str(s["interval_weeks"]))
        var_months = tk.StringVar(value=str(s["interval_months"]))
        var_mday = tk.StringVar(value=str(s["month_day"]))
        wd_codes = list(mswb.WEEKDAYS)
        wd_labels = [T("auto.weekday." + c) for c in wd_codes]
        label_to_code = dict(zip(wd_labels, wd_codes))
        code_to_label = dict(zip(wd_codes, wd_labels))
        cur_wd = s.get("weekday") if s.get("weekday") in wd_codes else "MON"
        var_wd = tk.StringVar(value=code_to_label[cur_wd])
        var_keep = tk.StringVar(value=str(s["keep_max"]))

        ttk.Checkbutton(box, text=T("auto.dlg.enable"), variable=var_en).pack(anchor="w")

        mf = ttk.LabelFrame(box, text=T("auto.dlg.mode"), padding=(10, 6))
        mf.pack(fill="x", pady=(10, 0))
        r1 = ttk.Frame(mf)
        r1.pack(fill="x")
        ttk.Radiobutton(r1, text=T("auto.dlg.mode.daily"), value="daily",
                        variable=var_mode).pack(side="left")
        ttk.Spinbox(r1, from_=1, to=365, textvariable=var_days, width=5).pack(
            side="left", padx=(8, 4))
        ttk.Label(r1, text=T("auto.dlg.days")).pack(side="left")
        r2 = ttk.Frame(mf)
        r2.pack(fill="x", pady=(6, 0))
        ttk.Radiobutton(r2, text=T("auto.dlg.mode.weekly"), value="weekly",
                        variable=var_mode).pack(side="left")
        ttk.Spinbox(r2, from_=1, to=52, textvariable=var_weeks, width=5).pack(
            side="left", padx=(8, 4))
        ttk.Label(r2, text=T("auto.dlg.weeks")).pack(side="left")
        ttk.Combobox(r2, values=wd_labels, textvariable=var_wd, state="readonly",
                     width=10).pack(side="left", padx=(4, 0))
        r3 = ttk.Frame(mf)
        r3.pack(fill="x", pady=(6, 0))
        ttk.Radiobutton(r3, text=T("auto.dlg.mode.monthly"), value="monthly",
                        variable=var_mode).pack(side="left")
        ttk.Spinbox(r3, from_=1, to=12, textvariable=var_months, width=5).pack(
            side="left", padx=(8, 4))
        ttk.Label(r3, text=T("auto.dlg.months")).pack(side="left", padx=(0, 4))
        ttk.Spinbox(r3, from_=1, to=28, textvariable=var_mday, width=5).pack(side="left")
        ttk.Label(r3, text=T("auto.dlg.month_day")).pack(side="left", padx=(4, 0))
        r4 = ttk.Frame(mf)
        r4.pack(fill="x", pady=(8, 0))
        ttk.Label(r4, text=T("auto.dlg.at")).pack(side="left")
        ttk.Entry(r4, textvariable=var_time, width=8).pack(side="left", padx=(8, 0))

        kf = ttk.LabelFrame(box, text=T("auto.dlg.keep"), padding=(10, 6))
        kf.pack(fill="x", pady=(10, 0))
        kr = ttk.Frame(kf)
        kr.pack(fill="x")
        ttk.Spinbox(kr, from_=0, to=999, textvariable=var_keep, width=6).pack(side="left")
        ttk.Label(kr, text=T("auto.dlg.keep.hint"), style="Hint.TLabel",
                  wraplength=460, justify="left").pack(side="left", padx=(10, 0))

        task_ok = task_status()
        ttk.Label(box, text=T("auto.dlg.task",
                              state=T("auto.task.on") if task_ok else T("auto.task.off")),
                  style="Hint.TLabel").pack(anchor="w", pady=(10, 0))
        ttk.Label(box, text=T("auto.dlg.note"), style="Hint.TLabel", wraplength=520,
                  justify="left").pack(anchor="w", pady=(4, 0))

        bar = ttk.Frame(box)
        bar.pack(fill="x", pady=(12, 0))

        def _iv(var, lo, hi, fallback):
            try:
                n = int(var.get().strip())
                if lo <= n <= hi:
                    return n
            except ValueError:
                pass
            return fallback

        def save():
            import re as _re
            t = var_time.get().strip()
            if not _re.match(r"^([01]\d|2[0-3]):[0-5]\d$", t):
                messagebox.showwarning(T("auto.dlg.title"), T("auto.dlg.valid.time"), parent=top)
                return
            mode = var_mode.get()
            err = None
            if mode == "daily":
                try:
                    n = int(var_days.get().strip())
                    if not (1 <= n <= 365):
                        raise ValueError
                except ValueError:
                    err = "auto.dlg.valid.days"
            elif mode == "weekly":
                try:
                    n = int(var_weeks.get().strip())
                    if not (1 <= n <= 52):
                        raise ValueError
                except ValueError:
                    err = "auto.dlg.valid.weeks"
            elif mode == "monthly":
                try:
                    n = int(var_months.get().strip())
                    if not (1 <= n <= 12):
                        raise ValueError
                except ValueError:
                    err = "auto.dlg.valid.months"
                if not err:
                    try:
                        d = int(var_mday.get().strip())
                        if not (1 <= d <= 28):
                            raise ValueError
                    except ValueError:
                        err = "auto.dlg.valid.month_day"
            else:
                err = "auto.dlg.valid.time"
            if err:
                messagebox.showwarning(T("auto.dlg.title"), T(err), parent=top)
                return
            try:
                keep = int(var_keep.get().strip())
                if not (0 <= keep <= 999):
                    raise ValueError
            except ValueError:
                messagebox.showwarning(T("auto.dlg.title"), T("auto.dlg.valid.keep"), parent=top)
                return
            patch = {"auto_enabled": bool(var_en.get()), "schedule_mode": mode,
                     "schedule_time": t,
                     "interval_days": _iv(var_days, 1, 365, s["interval_days"]),
                     "interval_weeks": _iv(var_weeks, 1, 52, s["interval_weeks"]),
                     "interval_months": _iv(var_months, 1, 12, s["interval_months"]),
                     "weekday": label_to_code.get(var_wd.get(), s["weekday"]),
                     "month_day": _iv(var_mday, 1, 28, s["month_day"]),
                     "keep_max": keep}
            try:
                saved = mswb.save_settings(patch)
            except OSError as e:
                messagebox.showerror(T("auto.dlg.title"), str(e), parent=top)
                return
            top.destroy()
            self.refresh_quick()
            try:
                reg = apply_schedule(saved)
            except RuntimeError as e:
                messagebox.showerror(T("auto.dlg.title"),
                                     T("auto.dlg.sched_fail", err=e))
                self._refresh_auto_row()
                return
            status = i18n.auto_status_text(saved, reg)
            last = saved.get("last_auto") or T("auto.last.never")
            messagebox.showinfo(
                T("auto.dlg.saved.title"),
                T("auto.dlg.saved.msg", status=status,
                  task=T("auto.task.on") if reg else T("auto.task.off"), last=last))
            self._refresh_auto_row()

        ttk.Button(bar, text=T("dlg.cancel"), command=top.destroy).pack(side="right")
        ttk.Button(bar, text=T("auto.dlg.save"), style="Accent.TButton",
                   command=save).pack(side="right", padx=8)

    # ---------------- 使用指引页 ----------------
    def _build_guide(self):
        f = self.tab_guide
        top = ttk.Frame(f)
        top.pack(fill="x")
        tk.Label(top, text=T("guide.heading"), font=FONT_T, anchor="w").pack(side="left")
        ttk.Button(top, text=T("guide.state.refresh"),
                   command=self.refresh_quick).pack(side="right")
        ttk.Label(f, text=T("guide.subtitle"), style="Hint.TLabel").pack(anchor="w", pady=(2, 8))

        sf = ttk.LabelFrame(f, text=T("guide.state.title"), padding=(10, 6))
        sf.pack(fill="x")
        box = ttk.Frame(sf)
        box.pack(fill="x")
        self.guide_state_txt = tk.Text(box, height=6, wrap="word", font=FONT,
                                       bg="#ffffff", relief="solid", borderwidth=1,
                                       padx=8, pady=6)
        sb = ttk.Scrollbar(box, command=self.guide_state_txt.yview)
        self.guide_state_txt.configure(yscrollcommand=sb.set)
        self.guide_state_txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        self.guide_state_txt.tag_configure("head", font=FONT_B, foreground="#1f6feb",
                                           spacing1=4)
        self.guide_state_txt.configure(state="disabled")

        qbar = ttk.Frame(sf)
        qbar.pack(fill="x", pady=(6, 0))
        ttk.Label(qbar, text=T("guide.state.quick"), style="Hint.TLabel").pack(side="left")
        for key, cmd in (("action.short.backup", self.quick_backup),
                         ("action.short.restore", self.quick_restore),
                         ("action.short.pack", self.quick_pack),
                         ("action.short.import", self.quick_import),
                         ("action.short.rollback", self.quick_rollback),
                         ("action.short.mark", self.quick_mark)):
            ttk.Button(qbar, text=T(key), command=cmd).pack(side="left", padx=(6, 0))

        tf = ttk.LabelFrame(f, text=T("guide.topics.title"), padding=(8, 6))
        tf.pack(fill="both", expand=True, pady=(8, 0))
        body = ttk.Frame(tf)
        body.pack(fill="both", expand=True)

        self._guide_topics = i18n.guide_topics()
        self.guide_list = tk.Listbox(body, width=38, font=FONT, activestyle="none",
                                     exportselection=False)
        for t in self._guide_topics:
            self.guide_list.insert("end", "  " + t["title"])
        self.guide_list.pack(side="left", fill="y")

        right = ttk.Frame(body)
        right.pack(side="left", fill="both", expand=True, padx=(10, 0))
        actbar = ttk.Frame(right)
        actbar.pack(side="bottom", fill="x", pady=(6, 0))
        self.guide_action_btn = ttk.Button(actbar, text="", style="Accent.TButton",
                                           command=self._run_guide_action)
        txtf = ttk.Frame(right)
        txtf.pack(fill="both", expand=True)
        self.guide_text = tk.Text(txtf, height=10, wrap="word", font=FONT, bg="#ffffff",
                                  relief="solid", borderwidth=1, padx=12, pady=10,
                                  state="disabled")
        gsb = ttk.Scrollbar(txtf, command=self.guide_text.yview)
        self.guide_text.configure(yscrollcommand=gsb.set)
        self.guide_text.pack(side="left", fill="both", expand=True)
        gsb.pack(side="right", fill="y")
        self.guide_text.tag_configure("h1", font=("Microsoft YaHei UI", 13, "bold"),
                                      foreground="#1f2937", spacing3=6)
        self.guide_text.tag_configure("h2", font=("Microsoft YaHei UI", 10, "bold"),
                                      foreground="#1f6feb", spacing1=9, spacing3=3)
        self.guide_text.tag_configure("body", font=FONT, spacing1=1, spacing3=1,
                                      lmargin1=4)
        self.guide_text.tag_configure("warn", font=FONT, foreground="#a33a2b", spacing1=1,
                                      spacing3=1, lmargin1=4)
        self.guide_text.tag_configure("code", font=("Consolas", 9), foreground="#374151",
                                      spacing1=1, spacing3=1, lmargin1=22)

        self.guide_list.bind("<<ListboxSelect>>", self._on_guide_select)
        self.guide_list.selection_set(0)
        self._show_guide_topic(0)

    def _on_guide_select(self, event=None):
        sel = self.guide_list.curselection() if self.guide_list is not None else ()
        if sel:
            self._show_guide_topic(sel[0])

    def _show_guide_topic(self, idx):
        if not (0 <= idx < len(self._guide_topics)) or self.guide_text is None:
            return
        self._guide_sel = idx
        t = self._guide_topics[idx]
        txt = self.guide_text
        txt.configure(state="normal")
        txt.delete("1.0", "end")
        txt.insert("end", t["title"] + "\n", ("h1",))
        for raw in (t["body"] or "").splitlines():
            line = raw.rstrip()
            if line.startswith("## "):
                txt.insert("end", line[3:] + "\n", ("h2",))
            elif line.startswith("· "):
                txt.insert("end", "  • " + line[2:] + "\n", ("body",))
            elif line.startswith("⚠ "):
                txt.insert("end", "  " + line + "\n", ("warn",))
            elif line.startswith("$ "):
                txt.insert("end", "    " + line[2:] + "\n", ("code",))
            elif line:
                txt.insert("end", "  " + line + "\n", ("body",))
            else:
                txt.insert("end", "\n", ("body",))
        txt.configure(state="disabled")
        txt.yview_moveto(0)
        act = t.get("action")
        if act and act != "refresh":
            name = T("action." + act)
            self._guide_action = act
            self.guide_action_btn.configure(text=T("guide.run_action", name=name))
            self.guide_action_btn.pack(side="right")
        else:
            self._guide_action = None
            self.guide_action_btn.pack_forget()

    def _render_guide_state(self, facts, diag):
        txt = self.guide_state_txt
        if txt is None:
            return
        try:
            txt.configure(state="normal")
            txt.delete("1.0", "end")
            for line in diag["lines"]:
                txt.insert("end", "· " + line + "\n")
            for a in diag["advice"]:
                txt.insert("end", T("guide.advice.line", title=a["title"], body=a["body"]) + "\n",
                           ("head",))
            txt.configure(state="disabled")
        except tk.TclError:
            pass

    def _run_guide_action(self):
        fn = {
            "backup": self.quick_backup,
            "restore": self.quick_restore,
            "pack": self.quick_pack,
            "import": self.quick_import,
            "rollback": self.quick_rollback,
            "mark": self.quick_mark,
            "doctor": self._show_doctor,
            "auto": self._open_auto_settings,
        }.get(self._guide_action or "")
        if fn:
            fn()

    def quick_backup(self):
        def job(log):
            arc, _z, idx = mswb.do_backup(make_zip=True, progress=log)
            v = mswb.do_verify(arc)
            return arc, idx, v

        def done(r):
            arc, idx, v = r
            self.refresh_quick()
            self.w(T("bak.log.done", arc=arc, files=idx["files"],
                     size=mswb.human_size(idx["bytes"])))
            ok = not v["problems"]
            extra = ""
            if not ok:
                extra = T("bak.dlg.first_problem", kind=v["problems"][0][0],
                          rel=v["problems"][0][1])
                for kind, rel in v["problems"][:10]:
                    self.w(T("problem.line", kind=kind, rel=rel))
            msg = T("bak.dlg.msg", arc=arc, files=idx["files"],
                    size=mswb.human_size(idx["bytes"]), ok=v["ok"], bad=v["bad"],
                    missing=v["missing"], extra=extra,
                    verdict=T("bak.dlg.verdict_ok") if ok else T("bak.dlg.verdict_bad"))
            if messagebox.askyesno(T("bak.dlg.title"), T("bak.dlg.ask_open", msg=msg)):
                self._open(arc)

        self.run(job, T("bak.run"), done)

    def _choose_backup(self, cands, title=None):
        title = title or T("choose.default_title")
        top = tk.Toplevel(self)
        top.title(T("choose.title"))
        top.transient(self)
        top.grab_set()
        ttk.Label(top, text=T("choose.header", title=title), font=FONT_B).pack(
            anchor="w", padx=14, pady=(12, 4))
        lb = tk.Listbox(top, height=min(10, max(3, len(cands))), width=72, font=FONT,
                        activestyle="none")
        for c in cands:
            lb.insert("end", T("choose.item", when=fmt_time(c["mtime"]),
                               size=mswb.human_size(c["bytes"]), files=c["files"]))
        lb.selection_set(0)
        lb.pack(padx=14, pady=6, fill="both", expand=True)
        picked = {"i": None}

        def ok():
            sel = lb.curselection()
            picked["i"] = sel[0] if sel else 0
            top.destroy()

        bar = ttk.Frame(top)
        bar.pack(fill="x", padx=14, pady=(0, 12))
        ttk.Button(bar, text=T("dlg.cancel"), command=top.destroy).pack(side="right")
        ttk.Button(bar, text=T("dlg.ok"), style="Accent.TButton", command=ok).pack(
            side="right", padx=8)
        lb.bind("<Double-Button-1>", lambda e: ok())
        top.wait_window()
        return picked["i"]

    def _apply(self, path, kind):
        label = T("apply.label." + kind)
        if not self._ensure_closed():
            return
        if not messagebox.askyesno(T("apply.confirm.title", label=label),
                                   T("apply.confirm.msg", path=path)):
            return

        def job(log):
            v = mswb.do_verify(path)
            if v["problems"]:
                raise RuntimeError(T("apply.verify_failed", n=len(v["problems"]),
                                     kind=v["problems"][0][0], rel=v["problems"][0][1]))
            return mswb.do_restore(path, yes=True, progress=log)

        def done(res):
            self.refresh_quick()
            lines = [T("apply.done.line", dest=x["dest"], files=x["files"],
                       ok=x.get("checked", 0) - x.get("bad", 0), bad=x.get("bad", 0))
                     for x in res]
            messagebox.showinfo(T("apply.done.title." + kind),
                                T("apply.done.msg", lines="\n\n".join(lines)))

        self.run(job, T("apply.run." + kind), done)

    def quick_restore(self):
        cands = list_local_backups()
        if not cands:
            messagebox.showinfo(T("restore.no_archive.title"), T("restore.no_archive.msg"))
            return
        if len(cands) == 1:
            c = cands[0]
        else:
            i = self._choose_backup(cands)
            if i is None:
                return
            c = cands[i]
        self._apply(c["path"], "restore")

    def quick_pack(self):
        cands = list_local_backups()
        if not cands:
            messagebox.showinfo(T("restore.no_archive.title"), T("restore.no_archive.msg"))
            return
        c = cands[0]
        desk = os.path.join(os.path.expanduser("~"), "Desktop")
        if not os.path.isdir(desk):
            desk = mswb.default_out_dir()
        out = os.path.join(desk, "白板存档-%s.mswbpack" % time.strftime("%Y%m%d-%H%M"))
        n = 1
        while os.path.exists(out):
            out = os.path.join(desk, "白板存档-%s(%d).mswbpack"
                               % (time.strftime("%Y%m%d-%H%M"), n))
            n += 1

        def job(log):
            return mswb.do_pack(c["path"], out, progress=log)

        def done(p):
            messagebox.showinfo(T("pack.dlg.title"),
                                T("pack.dlg.msg", path=p,
                                  size=mswb.human_size(os.path.getsize(p))))

        self.run(job, T("pack.run"), done)

    def quick_import(self):
        src = messagebox.askyesnocancel(T("import.choose.title"), T("import.choose.msg"))
        if src is None:
            return
        if src:
            p = filedialog.askopenfilename(
                title=T("import.dlg.file_title"),
                filetypes=[(T("import.ft.mswbpack"), "*.mswbpack"),
                           (T("import.ft.zip"), "*.zip"),
                           (T("import.ft.all"), "*.*")])
        else:
            p = filedialog.askdirectory(title=T("import.dlg.dir_title"))
        if not p:
            return
        self._apply(p, "import")

    def _choose_rollback(self, groups):
        top = tk.Toplevel(self)
        top.title(T("rb.dialog.title"))
        top.transient(self)
        top.grab_set()
        tk.Label(top, text=T("rb.dialog.header"), font=FONT_B,
                 justify="left").pack(anchor="w", padx=14, pady=(12, 4))
        lb = tk.Listbox(top, height=min(10, max(3, len(groups))), width=76, font=FONT,
                        activestyle="none")
        for g in groups:
            lb.insert("end", T("rb.dialog.item",
                               when=g["when"][:16],
                               manual=T("rb.dialog.manual") if g.get("manual") else "",
                               stores=len(g["items"]), files=g["files"],
                               size=mswb.human_size(g["bytes"])))
        lb.selection_set(0)
        lb.pack(padx=14, pady=6, fill="both", expand=True)
        picked = {"i": None}

        def ok():
            sel = lb.curselection()
            picked["i"] = sel[0] if sel else 0
            top.destroy()

        bar = ttk.Frame(top)
        bar.pack(fill="x", padx=14, pady=(0, 12))
        ttk.Button(bar, text=T("dlg.cancel"), command=top.destroy).pack(side="right")
        ttk.Button(bar, text=T("rb.btn.restore"), style="Accent.TButton",
                   command=ok).pack(side="right", padx=8)
        lb.bind("<Double-Button-1>", lambda e: ok())
        top.wait_window()
        return picked["i"]

    def quick_merge(self):
        """傻瓜式融合：当前本机白板数据（自动快照作底库） + 另一份存档 → 询问是否立即写入本机。"""
        store = mswb._default_live_store()
        if not store:
            messagebox.showinfo(T("merge.q.no_store.title"), T("merge.q.no_store.msg"))
            return
        src = messagebox.askyesnocancel(T("merge.q.pick.title"), T("merge.q.pick.msg"))
        if src is None:
            return
        if src:
            p = filedialog.askopenfilename(
                title=T("merge.q.dlg.file"),
                filetypes=[(T("import.ft.mswbpack"), "*.mswbpack"),
                           (T("import.ft.zip"), "*.zip"),
                           (T("merge.ft.man"), "manifest.json"),
                           (T("import.ft.all"), "*.*")])
            if p and os.path.basename(p).lower() == "manifest.json":
                p = os.path.dirname(p)
        else:
            p = filedialog.askdirectory(title=T("merge.q.dlg.dir"))
        if not p:
            return
        if os.path.normcase(os.path.abspath(p)) == os.path.normcase(os.path.abspath(store["path"])):
            messagebox.showinfo(T("dlg.ok"), T("merge.tip.same"))
            return
        if not messagebox.askyesno(T("merge.q.confirm.title"),
                                   T("merge.q.confirm.msg", extra=p)):
            return

        def job(log):
            log(T("merge.q.log.base", path=store["path"]))
            tmp = tempfile.mkdtemp(prefix="mswb_base_")
            base = os.path.join(tmp, "base")
            try:
                shutil.copytree(store["path"], base,
                                ignore=shutil.ignore_patterns("LOCK", "LOG", "LOG.OLD"))
                return mswb.do_merge(base, p, out=None, log=log)
            finally:
                shutil.rmtree(tmp, ignore_errors=True)

        def done(r):
            self.refresh_quick()
            try:
                self.var_merge_out.set(r["out"])
                self.lbl_merge_res.configure(text=T("merge.res", path=r["out"], cards=r["cards"],
                                                     remapped=r["remapped"], puts=r["puts"]))
            except Exception:  # noqa: BLE001
                pass
            self.w(T("merge.done.log", path=r["out"], cards=r["cards"], remapped=r["remapped"]))
            if messagebox.askyesno(T("merge.q.apply.title"),
                                   T("merge.q.apply.msg", path=r["out"], cards=r["cards"])):
                self._quick_merge_apply(r["out"])

        self.run(job, T("merge.run"), done)

    def _quick_merge_apply(self, merged_dir):
        if not self._ensure_closed():
            return
        if not messagebox.askyesno(T("merge.apply.title"), T("merge.apply.msg", path=merged_dir)):
            return

        def job(log):
            return mswb.apply_merged_store(merged_dir, yes=True, log=log)

        def done(r):
            self.refresh_quick()
            messagebox.showinfo(T("merge.apply.ok_title"),
                                T("merge.apply.ok_msg", dest=r["dest"], files=r["files"]))

        self.run(job, T("merge.apply.run"), done)

    def quick_mark(self):
        if whiteboard_running():
            if not messagebox.askyesno(T("close.title"), T("mark.running.msg")):
                return

        def job(log):
            return mswb.create_rollback_point(progress=log)

        def done(res):
            self.refresh_quick()
            files = sum(r["files"] for r in res)
            stamp = res[0]["stamp"]
            when = "%s-%s-%s %s:%s" % (stamp[0:4], stamp[4:6], stamp[6:8],
                                       stamp[9:11], stamp[11:13])
            messagebox.showinfo(
                T("mark.done.title"),
                T("mark.done.msg", stores=len(res), files=files,
                  size=mswb.human_size(sum(r["bytes"] for r in res)), when=when))

        self.run(job, T("mark.run"), done)

    def quick_rollback(self):
        groups = mswb.list_rollbacks()
        if not groups:
            messagebox.showinfo(T("rb.none.title"), T("rb.none.msg"))
            return
        i = self._choose_rollback(groups)
        if i is None:
            return
        g = groups[i]
        if not self._ensure_closed():
            return
        if not messagebox.askyesno(T("rb.confirm.title"),
                                   T("rb.confirm.msg", when=g["when"][:16])):
            return

        def job(log):
            return mswb.do_rollback(g, yes=True, progress=log)

        def done(res):
            self.refresh_quick()
            lines = []
            bad = 0
            for x in res:
                lines.append(T("rb.done.line", dest=x["dest"], files=x["files"],
                               ok=x["checked"] - x["bad"], bad=x["bad"]))
                bad += x["bad"]
            messagebox.showinfo(
                T("rb.done.title") if not bad else T("rb.done.title_bad"),
                T("rb.done.msg", lines="\n\n".join(lines)))

        self.run(job, T("rb.run"), done)

    def _show_doctor(self):
        lang = i18n.get_lang()

        def job(log):
            return mswb.doctor(progress=log, lang=lang)

        def done(r):
            lines = []
            for s in r["stores"]:
                lines.append("%s / %s" % (s["package"].split("_")[0], s["name"]))
                lines.append(T("doctor.store.files", files=s["files"], ldb=s["ldb"],
                               size=mswb.human_size(s["bytes"])))
                keys = s["keys"] if s["keys"] is not None else "?"
                lines.append(T("doctor.store.keys", keys=keys,
                               comp=s["comparator"] or T("doctor.store.comp_unknown")))
                if s["log"]:
                    lines.append(T("doctor.store.log", log=s["log"],
                                   recs=s["log_records"],
                                   state=T("doctor.store.log_clean") if s["log_clean"]
                                   else T("doctor.store.log_trunc")))
                else:
                    lines.append(T("doctor.store.nolog"))
            vers = T("list.sep").join(sorted({v["version"] for v in r["versions"]
                                              if v["version"]})) or T("doctor.versions_unknown")
            if r["warnings"]:
                wl = "\n".join(T("doctor.warning_line", w=w) for w in r["warnings"])
                body = T("doctor.warnings_head", n=len(r["warnings"]), body=wl)
            else:
                body = T("doctor.all_ok")
            messagebox.showinfo(
                T("doctor.title"),
                T("doctor.versions", vers=vers, tested=r["tested"],
                  lines="\n".join(lines) or T("doctor.nodata"), body=body))

        self.run(job, T("doctor.run"), done)

    def _show_about(self):
        top = tk.Toplevel(self)
        top.title(T("about.title"))
        top.geometry("780x640")
        top.transient(self)
        txt = tk.Text(top, wrap="word", font=("Microsoft YaHei UI", 9),
                      bg="#ffffff", relief="flat", padx=14, pady=12)
        sb = ttk.Scrollbar(top, command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        txt.insert("end", i18n.about_text(mswb.VERSION))
        txt.configure(state="disabled")

    # ---------------- 高级 · 备份恢复 ----------------
    def _build_backup(self):
        f = self.tab_backup
        ttk.Label(f, text=T("adv.backup.title"), font=FONT_B, style="TLabel").pack(anchor="w")
        ttk.Label(f, text=T("adv.backup.hint"), style="Hint.TLabel").pack(anchor="w", pady=(2, 6))

        cols = ("kind", "name", "size", "path")
        self.tv = ttk.Treeview(f, columns=cols, show="headings", height=8)
        for c, k, w in (("kind", "adv.backup.col.kind", 96),
                        ("name", "adv.backup.col.name", 215),
                        ("size", "adv.backup.col.size", 82),
                        ("path", "adv.backup.col.path", 520)):
            self.tv.heading(c, text=T(k))
            self.tv.column(c, width=w, anchor="w", stretch=(c == "path"))
        self.tv.pack(fill="both", expand=True)

        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=8)
        ttk.Button(bar, text=T("adv.backup.btn.rescan"),
                   command=self.refresh_sources).pack(side="left")
        self.var_zip = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text=T("adv.backup.chk.zip"),
                        variable=self.var_zip).pack(side="left", padx=12)
        ttk.Button(bar, text=T("adv.backup.btn.pickdir"),
                   command=self.pick_backup_dir).pack(side="left")
        self.lbl_out = ttk.Label(bar, text=mswb.default_out_dir(), style="Hint.TLabel")
        self.lbl_out.pack(side="left", padx=8)
        ttk.Button(bar, text=T("adv.backup.btn.backup"), style="Accent.TButton",
                   command=self.do_backup).pack(side="right")

        ttk.Separator(f).pack(fill="x", pady=10)
        ttk.Label(f, text=T("adv.backup.sec.restore"), font=FONT_B).pack(anchor="w")
        ttk.Label(f, text=T("adv.backup.hint.restore"),
                  style="Hint.TLabel").pack(anchor="w", pady=(2, 6))
        row = ttk.Frame(f)
        row.pack(fill="x")
        self.var_arc = tk.StringVar()
        ttk.Entry(row, textvariable=self.var_arc).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text=T("adv.store.btn.browse"),
                   command=self.pick_archive).pack(side="left", padx=6)
        ttk.Button(row, text=T("adv.backup.btn.verify"),
                   command=self.do_verify).pack(side="left")
        ttk.Button(row, text=T("adv.backup.btn.restore"),
                   command=self.do_restore).pack(side="left", padx=6)

    def refresh_sources(self):
        for i in self.tv.get_children():
            self.tv.delete(i)
        self.stores = mswb.find_stores()
        self.files = mswb.find_board_files()
        for s in self.stores:
            self.tv.insert("", "end", values=(T("adv.backup.kind.store"),
                                              s["package"] + "\\" + s["name"],
                                              mswb.human_size(s["bytes"]), s["path"]))
        for x in self.files:
            try:
                r = mswb.classify_board_file(x["path"])
                tag = T("verdict." + r["verdict"])
                if tag == "verdict." + r["verdict"]:
                    tag = T("adv.backup.kind.board")
            except Exception:  # noqa: BLE001
                tag = T("adv.backup.kind.board")
            self.tv.insert("", "end", values=(tag, os.path.basename(x["path"]),
                                              mswb.human_size(x["size"]), x["path"]))
        msg = T("status.found", stores=len(self.stores), files=len(self.files))
        if mswb.FOREIGN_SKIPPED["count"]:
            msg += T("status.found.skipped", n=mswb.FOREIGN_SKIPPED["count"])
        self.status.configure(text=msg)

    def pick_backup_dir(self):
        d = filedialog.askdirectory(title=T("adv.backup.dlg.pickdir"))
        if d:
            self.lbl_out.configure(text=d)

    def pick_archive(self):
        p = filedialog.askopenfilename(
            title=T("adv.backup.dlg.pickarchive"),
            filetypes=[(T("adv.backup.ft.zip"), "*.zip"),
                       (T("adv.backup.ft.manifest"), "manifest.json"),
                       (T("adv.backup.ft.all"), "*.*")])
        if p:
            if os.path.basename(p).lower() == "manifest.json":
                p = os.path.dirname(p)
            self.var_arc.set(p)

    def do_backup(self):
        out = self.lbl_out.cget("text")
        zipit = self.var_zip.get()
        files = self.files

        def job(log):
            arc, z, idx = mswb.do_backup(out_root=out, stores=self.stores,
                                         board_files=files, make_zip=zipit, progress=log)
            return arc, z, idx

        def done(r):
            arc, z, idx = r
            self.refresh_quick()
            self.w(T("adv.backup.done.log1", arc=arc))
            self.w(T("adv.backup.done.log2", files=idx["files"],
                     size=mswb.human_size(idx["bytes"])))
            if z:
                self.w(T("adv.backup.done.log3", z=z))
            if messagebox.askyesno(T("adv.backup.done.title"),
                                   T("adv.backup.done.msg", arc=arc)):
                self._open(arc)

        self.run(job, T("adv.backup.run"), done)

    def do_verify(self):
        arc = self.var_arc.get().strip()
        if not arc:
            messagebox.showinfo(T("dlg.ok"), T("adv.backup.tip.empty"))
            return

        def job(log):
            return mswb.do_verify(arc)

        def done(r):
            msg = T("adv.backup.verify.line", entries=r["entries"],
                    size=mswb.human_size(r["bytes"]), ok=r["ok"], bad=r["bad"],
                    missing=r["missing"])
            for k, rel in r["problems"][:10]:
                self.w(T("problem.line", kind=k, rel=rel))
            if r["problems"]:
                messagebox.showwarning(T("adv.backup.verify.title"),
                                       T("adv.backup.verify.bad", msg=msg))
            else:
                messagebox.showinfo(T("adv.backup.verify.title"),
                                    T("adv.backup.verify.ok", msg=msg))

        self.run(job, T("adv.backup.run.verify"), done)

    def do_restore(self):
        arc = self.var_arc.get().strip()
        if not arc:
            messagebox.showinfo(T("dlg.ok"), T("adv.backup.tip.empty"))
            return
        if not self._ensure_closed():
            return
        if not messagebox.askyesno(T("adv.backup.confirm.title"),
                                   T("adv.backup.confirm.msg")):
            return

        def job(log):
            return mswb.do_restore(arc, yes=True, force=False, progress=log)

        def done(r):
            lines = []
            bad = 0
            for x in r:
                self.w(T("adv.backup.restore.log", store=x["store"], dest=x["dest"],
                         files=x["files"]))
                lines.append(T("rb.done.line", dest=x["dest"], files=x["files"],
                               ok=x.get("checked", 0) - x.get("bad", 0),
                               bad=x.get("bad", 0)))
                bad += x.get("bad", 0)
            messagebox.showinfo(
                T("adv.backup.restore.done_title") if not bad
                else T("adv.backup.restore.done_title_bad"),
                T("adv.backup.restore.done.msg", lines="\n\n".join(lines)))

        self.run(job, T("adv.backup.restore.run"), done)

    # ---------------- 高级 · 本地库 ----------------
    def _build_store(self):
        f = self.tab_store
        ttk.Label(f, text=T("adv.store.head"), font=FONT_B).pack(anchor="w")
        ttk.Label(f, text=T("adv.store.hint"), style="Hint.TLabel",
                  wraplength=940, justify="left").pack(anchor="w", pady=(2, 8))

        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Label(row, text=T("adv.store.label.dir")).pack(side="left")
        ttk.Button(row, text=T("adv.store.btn.refresh"), width=8,
                   command=self.fill_stores).pack(side="right")
        ttk.Button(row, text=T("adv.store.btn.browse"), width=8,
                   command=self.pick_store).pack(side="right", padx=6)
        self.var_store = tk.StringVar()
        self.cb_store = ttk.Combobox(row, textvariable=self.var_store)
        self.cb_store.pack(side="left", fill="x", expand=True, padx=6)

        row2 = ttk.Frame(f)
        row2.pack(fill="x", pady=8)
        ttk.Button(row2, text=T("adv.store.btn.stats"),
                   command=self.store_stats).pack(side="left")
        ttk.Button(row2, text=T("adv.store.btn.dump"), style="Accent.TButton",
                   command=self.store_dump).pack(side="left", padx=8)
        ttk.Button(row2, text=T("adv.store.btn.opendir"),
                   command=self.open_export_dir).pack(side="left")

        self.txt_store = tk.Text(f, height=18, wrap="word", font=("Consolas", 9),
                                 bg="#ffffff", relief="solid", borderwidth=1,
                                 padx=10, pady=8)
        self.txt_store.pack(fill="both", expand=True, pady=(6, 0))
        self.export_dir = None
        self.fill_stores()

    def fill_stores(self):
        vals = ["%s  |  %s" % (s["package"] + "\\" + s["name"], s["path"])
                for s in mswb.find_stores()]
        self.cb_store["values"] = vals
        if vals and not self.var_store.get():
            self.var_store.set(vals[0])

    def pick_store(self):
        d = filedialog.askdirectory(title=T("adv.store.dlg.pick"))
        if d:
            self.var_store.set(d)

    def _store_path(self):
        v = self.var_store.get().strip()
        if "  |  " in v:
            v = v.split("  |  ")[-1]
        return v

    def store_stats(self):
        p = self._store_path()
        if not os.path.isdir(p):
            messagebox.showinfo(T("dlg.ok"), T("adv.store.invalid"))
            return

        def job(log):
            return mswb.read_leveldb(p)

        def done(kv):
            total = sum(len(v) for v in kv.values())
            sizes = sorted(((len(v), k.hex()) for k, v in kv.items()), reverse=True)[:10]
            lines = [T("adv.store.stats.head", path=p, keys=len(kv),
                       size=mswb.human_size(total))]
            for n, k in sizes:
                lines.append(T("adv.store.stats.line", size=mswb.human_size(n), key=k))
            self.txt_store.delete("1.0", "end")
            self.txt_store.insert("end", "\n".join(lines))

        self.run(job, T("adv.store.run.stats"), done)

    def store_dump(self):
        p = self._store_path()
        if not os.path.isdir(p):
            messagebox.showinfo(T("dlg.ok"), T("adv.store.invalid"))
            return

        def job(log):
            return mswb.do_dump(p, None, progress=log)

        def done(st):
            self.export_dir = st["out"]
            self.txt_store.delete("1.0", "end")
            self.txt_store.insert("end", json.dumps(st, ensure_ascii=False, indent=2)[:4000])
            messagebox.showinfo(T("adv.store.dump.title"),
                                T("adv.store.dump.msg", out=st["out"], keys=st["keys"],
                                  texts=st["texts"], assets=st["assets"]))

        self.run(job, T("adv.store.run.dump"), done)

    def open_export_dir(self):
        if self.export_dir and os.path.isdir(self.export_dir):
            self._open(self.export_dir)
        else:
            messagebox.showinfo(T("dlg.ok"), T("adv.store.open.none"))

    # ---------------- 高级 · 白板文件 ----------------
    def _build_file(self):
        f = self.tab_file
        ttk.Label(f, text=T("adv.file.head"), font=FONT_B).pack(anchor="w")
        ttk.Label(f, text=T("adv.file.hint"), style="Hint.TLabel", wraplength=940,
                  justify="left").pack(anchor="w", pady=(2, 8))

        row = ttk.Frame(f)
        row.pack(fill="x")
        self.var_file = tk.StringVar()
        ttk.Entry(row, textvariable=self.var_file).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text=T("adv.store.btn.browse"),
                   command=self.pick_board).pack(side="left", padx=6)

        row2 = ttk.Frame(f)
        row2.pack(fill="x", pady=8)
        ttk.Button(row2, text=T("adv.file.btn.check"), style="Accent.TButton",
                   command=self.file_check).pack(side="left")
        ttk.Button(row2, text=T("adv.file.btn.info"),
                   command=self.file_info).pack(side="left", padx=8)
        ttk.Button(row2, text=T("adv.file.btn.export"),
                   command=self.file_export).pack(side="left")
        ttk.Button(row2, text=T("adv.file.btn.preview"),
                   command=self.file_preview).pack(side="left", padx=8)
        ttk.Button(row2, text=T("adv.file.btn.rebuild"),
                   command=self.file_rebuild).pack(side="left")

        self.txt_file = tk.Text(f, height=18, wrap="none", font=("Consolas", 9),
                                bg="#ffffff", relief="solid", borderwidth=1,
                                padx=10, pady=8)
        sb = ttk.Scrollbar(f, command=self.txt_file.yview)
        self.txt_file.configure(yscrollcommand=sb.set)
        self.txt_file.pack(side="left", fill="both", expand=True, pady=(6, 0))
        sb.pack(side="right", fill="y", pady=(6, 0))

    def pick_board(self):
        p = filedialog.askopenfilename(
            title=T("adv.file.dlg.pick"),
            filetypes=[(T("adv.file.ft.board"), "*.whiteboard"),
                       (T("adv.backup.ft.all"), "*.*")])
        if p:
            self.var_file.set(p)

    def _file(self):
        p = self.var_file.get().strip().strip('"')
        if not os.path.isfile(p):
            messagebox.showinfo(T("dlg.ok"), T("adv.file.invalid"))
            return None
        return p

    def file_check(self):
        p = self._file()
        if not p:
            return
        lang = i18n.get_lang()

        def job(log):
            return mswb.classify_board_file(p, lang=lang)

        def done(r):
            self.txt_file.delete("1.0", "end")
            ev = "\n".join("· " + e for e in r["evidence"])
            self.txt_file.insert("end", T("adv.file.check.result",
                                          verdict=r["verdict_text"], evidence=ev) + "\n")
            if r["texts"]:
                self.txt_file.insert("end", T("adv.file.check.texts",
                                              texts=" / ".join(r["texts"])) + "\n")
            if r["verdict"] == "synthetic":
                self.txt_file.insert("end", T("adv.file.check.synth") + "\n")
            self.w(T("adv.file.log.check", name=os.path.basename(p), verdict=r["verdict"]))

        self.run(job, T("adv.file.btn.check"), done)

    def file_info(self):
        p = self._file()
        if not p:
            return

        def job(log):
            return mswb.Whiteboard(p).summary_info()

        def done(info):
            self.txt_file.delete("1.0", "end")
            self.txt_file.insert("end", json.dumps(info, ensure_ascii=False, indent=2))

        self.run(job, T("adv.file.btn.info"), done)

    def file_export(self):
        p = self._file()
        if not p:
            return
        out = filedialog.askdirectory(title=T("adv.backup.dlg.pickdir"))
        if not out:
            return

        def job(log):
            return export_any(p, out, log)

        def done(paths):
            self.w(T("adv.file.export.log", n=len(paths), out=out))
            for x in paths:
                self.w("  " + x)
            if messagebox.askyesno(T("adv.file.export.title"),
                                   T("adv.file.export.msg", n=len(paths), out=out)):
                self._open(out)

        self.run(job, T("adv.file.run.export"), done)

    def file_preview(self):
        p = self._file()
        if not p:
            return

        def job(log):
            tmp = os.path.join(os.environ.get("TEMP", os.path.expanduser("~")), "mswb_preview")
            os.makedirs(tmp, exist_ok=True)
            svg = export_svg_of(p, tmp, log)
            if not svg:
                return None, None
            png = svg[:-4] + ".png"
            try:
                os.remove(png)          # 清掉上次的预览，避免渲染失败时误用旧图
            except OSError:
                pass
            ok, _msg = mswb.svg_to_png(svg, png, 1400, 1000)
            return svg, (png if ok else None)

        def done(r):
            svg, png = r
            if not svg:
                messagebox.showinfo(T("adv.file.preview.dlg"), T("adv.file.preview.empty"))
                return
            self._open(png if png else svg)

        self.run(job, T("adv.file.run.preview"), done)

    def file_rebuild(self):
        p = self._file()
        if not p or not p.lower().endswith(".whiteboard"):
            messagebox.showinfo(T("dlg.ok"), T("adv.file.rebuild.only"))
            return
        out = filedialog.asksaveasfilename(title=T("adv.file.dlg.save"),
                                           defaultextension=".whiteboard",
                                           filetypes=[(T("adv.file.ft.board"), "*.whiteboard")])
        if not out:
            return

        def job(log):
            wb = mswb.Whiteboard(p)
            with open(out, "wb") as f:
                f.write(wb.rebuild_bytes())
            wb2 = mswb.Whiteboard(out)
            same = json.dumps(wb.data, sort_keys=True, ensure_ascii=False) == \
                json.dumps(wb2.data, sort_keys=True, ensure_ascii=False)
            return out, same

        def done(r):
            out, same = r
            messagebox.showinfo(T("adv.file.rebuild.title"),
                                T("adv.file.rebuild.msg", out=out,
                                  state=T("adv.file.rebuild.ok") if same
                                  else T("adv.file.rebuild.bad")))

        self.run(job, T("adv.file.rebuild.run"), done)

    # ---------------- 高级 · 迁移包 ----------------
    def _build_conv(self):
        f = self.tab_conv
        ttk.Label(f, text=T("adv.conv.head"), font=FONT_B).pack(anchor="w")
        ttk.Label(f, text=T("adv.conv.hint"), style="Hint.TLabel", wraplength=940,
                  justify="left").pack(anchor="w", pady=(2, 10))

        box = ttk.LabelFrame(f, text=T("adv.conv.box1"), padding=10)
        box.pack(fill="x")
        r1 = ttk.Frame(box)
        r1.pack(fill="x")
        ttk.Label(r1, text=T("adv.conv.label.arc"), width=14).pack(side="left")
        self.var_pack_src = tk.StringVar()
        ttk.Entry(r1, textvariable=self.var_pack_src).pack(side="left", fill="x", expand=True)
        ttk.Button(r1, text=T("adv.conv.btn.usearc"),
                   command=self.use_arc).pack(side="left", padx=6)
        ttk.Button(r1, text=T("adv.store.btn.browse"),
                   command=self.pick_archive_for_pack).pack(side="left")
        r2 = ttk.Frame(box)
        r2.pack(fill="x", pady=(8, 0))
        ttk.Button(r2, text=T("adv.conv.btn.pack"), style="Accent.TButton",
                   command=self.do_pack).pack(side="left")
        ttk.Label(r2, text=T("adv.conv.tip.pack"),
                  style="Hint.TLabel").pack(side="left", padx=10)

        box2 = ttk.LabelFrame(f, text=T("adv.conv.box2"), padding=10)
        box2.pack(fill="x", pady=12)
        r3 = ttk.Frame(box2)
        r3.pack(fill="x")
        ttk.Label(r3, text=T("adv.conv.label.pack"), width=14).pack(side="left")
        self.var_unpack_src = tk.StringVar()
        ttk.Entry(r3, textvariable=self.var_unpack_src).pack(side="left", fill="x", expand=True)
        ttk.Button(r3, text=T("adv.store.btn.browse"),
                   command=self.pick_pack).pack(side="left", padx=6)
        r4 = ttk.Frame(box2)
        r4.pack(fill="x", pady=(8, 0))
        ttk.Button(r4, text=T("adv.conv.btn.unpack"), style="Accent.TButton",
                   command=self.do_unpack).pack(side="left")
        ttk.Label(r4, text=T("adv.conv.tip.unpack"),
                  style="Hint.TLabel").pack(side="left", padx=10)

        ttk.Label(f, text=T("adv.conv.tip"), style="Hint.TLabel", justify="left",
                  wraplength=940).pack(anchor="w", pady=10)

    def use_arc(self):
        p = self.var_arc.get().strip()
        if p:
            self.var_pack_src.set(p)

    def pick_archive_for_pack(self):
        p = filedialog.askopenfilename(
            title=T("adv.conv.dlg.pickarc"),
            filetypes=[(T("adv.backup.ft.zip"), "*.zip"),
                       (T("adv.conv.ft.man"), "manifest.json"),
                       (T("adv.backup.ft.all"), "*.*")])
        if not p:
            return
        if os.path.basename(p).lower() == "manifest.json":
            p = os.path.dirname(p)
        self.var_pack_src.set(p)

    def pick_pack(self):
        p = filedialog.askopenfilename(title=T("adv.conv.dlg.pickpack"),
                                       filetypes=[(T("adv.conv.ft.pack"), "*.mswbpack"),
                                                  (T("adv.backup.ft.all"), "*.*")])
        if p:
            self.var_unpack_src.set(p)

    def do_pack(self):
        arc = self.var_pack_src.get().strip().strip('"')
        if not arc:
            messagebox.showinfo(T("dlg.ok"), T("adv.conv.tip.arc_empty"))
            return
        out = filedialog.asksaveasfilename(title=T("adv.conv.dlg.savepack"),
                                           defaultextension=".mswbpack",
                                           filetypes=[(T("adv.conv.ft.pack"), "*.mswbpack")])
        if not out:
            return

        def job(log):
            return mswb.do_pack(arc, out, progress=log)

        def done(p):
            self.w(T("adv.conv.done.log", path=p, size=mswb.human_size(os.path.getsize(p))))
            messagebox.showinfo(T("adv.conv.done.title"),
                                "%s\n\n%s" % (p, mswb.human_size(os.path.getsize(p))))

        self.run(job, T("adv.conv.run.pack"), done)

    def do_unpack(self):
        pack = self.var_unpack_src.get().strip().strip('"')
        if not pack:
            messagebox.showinfo(T("dlg.ok"), T("adv.conv.tip.pack_empty"))
            return

        def job(log):
            return mswb.do_unpack(pack, progress=log)

        def done(r):
            root, v = r
            if root is None:
                messagebox.showwarning(
                    T("adv.conv.unpack.bad_title"),
                    T("adv.conv.unpack.bad_msg", ok=v["ok"], bad=v["bad"],
                      missing=v["missing"]))
                return
            messagebox.showinfo(T("adv.conv.unpack.ok_title"),
                                T("adv.conv.unpack.ok_msg", root=root, ok=v["ok"],
                                  bad=v["bad"], missing=v["missing"]))
            self.var_arc.set(root)

        self.run(job, T("adv.conv.run.unpack"), done)


    # ---------------- 融合两份存档 ----------------
    def _build_merge(self):
        f = self.tab_merge
        tk.Label(f, text=T("merge.heading"), font=("Microsoft YaHei UI", 15, "bold"),
                 anchor="w").pack(fill="x")
        ttk.Label(f, text=T("merge.hint"), style="Hint.TLabel", wraplength=940,
                  justify="left").pack(anchor="w", pady=(4, 10))

        box = ttk.LabelFrame(f, text=T("merge.box"), padding=10)
        box.pack(fill="x")
        self.var_merge_a = tk.StringVar()
        self.var_merge_b = tk.StringVar()
        self.var_merge_out = tk.StringVar()
        rows = (("merge.label.a", self.var_merge_a, self.pick_merge_a_dir, self.pick_merge_a_zip),
                ("merge.label.b", self.var_merge_b, self.pick_merge_b_dir, self.pick_merge_b_zip))
        for i, (key, var, cmd_dir, cmd_zip) in enumerate(rows):
            r = ttk.Frame(box)
            r.pack(fill="x", pady=(0 if i == 0 else 8, 0))
            ttk.Label(r, text=T(key), width=17).pack(side="left")
            ttk.Entry(r, textvariable=var).pack(side="left", fill="x", expand=True)
            ttk.Button(r, text=T("merge.btn.dir"), command=cmd_dir).pack(side="left", padx=(6, 0))
            ttk.Button(r, text=T("merge.btn.zip"), command=cmd_zip).pack(side="left", padx=(4, 0))
        r3 = ttk.Frame(box)
        r3.pack(fill="x", pady=(8, 0))
        ttk.Label(r3, text=T("merge.label.out"), width=17).pack(side="left")
        ttk.Entry(r3, textvariable=self.var_merge_out).pack(side="left", fill="x", expand=True)
        ttk.Button(r3, text=T("merge.btn.dir"), command=self.pick_merge_out).pack(side="left", padx=(6, 0))

        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(10, 0))
        ttk.Button(bar, text=T("merge.btn.run"), style="Accent.TButton",
                   command=self.do_merge).pack(side="left")
        ttk.Button(bar, text=T("merge.btn.apply"),
                   command=self.do_apply_merge).pack(side="left", padx=8)
        ttk.Button(bar, text=T("merge.btn.open"),
                   command=self.open_merge_out).pack(side="left")
        self.lbl_merge_res = ttk.Label(f, text="", style="Hint.TLabel", wraplength=940,
                                       justify="left")
        self.lbl_merge_res.pack(anchor="w", pady=(10, 0))
        ttk.Label(f, text=T("merge.note"), style="Hint.TLabel", wraplength=940,
                  justify="left").pack(anchor="w", pady=(8, 0))

    def _pick_merge_file(self, var):
        p = filedialog.askopenfilename(
            title=T("merge.dlg.zip"),
            filetypes=[(T("merge.ft.zip"), "*.zip *.mswbpack"),
                       (T("merge.ft.man"), "manifest.json"),
                       (T("adv.backup.ft.all"), "*.*")])
        if not p:
            return
        if os.path.basename(p).lower() == "manifest.json":
            p = os.path.dirname(p)
        var.set(p)

    def pick_merge_a_dir(self):
        p = filedialog.askdirectory(title=T("merge.dlg.dir"))
        if p:
            self.var_merge_a.set(p)

    def pick_merge_a_zip(self):
        self._pick_merge_file(self.var_merge_a)

    def pick_merge_b_dir(self):
        p = filedialog.askdirectory(title=T("merge.dlg.dir"))
        if p:
            self.var_merge_b.set(p)

    def pick_merge_b_zip(self):
        self._pick_merge_file(self.var_merge_b)

    def pick_merge_out(self):
        p = filedialog.askdirectory(title=T("merge.dlg.out"))
        if p:
            self.var_merge_out.set(p)

    def open_merge_out(self):
        p = self.var_merge_out.get().strip().strip('"')
        if p and os.path.exists(p):
            self._open(p)
        else:
            messagebox.showinfo(T("dlg.ok"), T("merge.tip.need_out"))

    def do_merge(self):
        a = self.var_merge_a.get().strip().strip('"')
        b = self.var_merge_b.get().strip().strip('"')
        if not a or not b:
            messagebox.showinfo(T("dlg.ok"), T("merge.tip.empty"))
            return
        if os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b)):
            messagebox.showinfo(T("dlg.ok"), T("merge.tip.same"))
            return
        out = self.var_merge_out.get().strip().strip('"') or None

        def job(log):
            return mswb.do_merge(a, b, out=out, log=log)

        def done(r):
            self.var_merge_out.set(r["out"])
            try:
                self.lbl_merge_res.configure(text=T("merge.res", path=r["out"], cards=r["cards"],
                                                     remapped=r["remapped"], puts=r["puts"]))
            except tk.TclError:
                pass
            self.w(T("merge.done.log", path=r["out"], cards=r["cards"], remapped=r["remapped"]))
            messagebox.showinfo(T("merge.done.title"),
                                T("merge.done.msg", path=r["out"], cards=r["cards"],
                                  remapped=r["remapped"]))

        self.run(job, T("merge.run"), done)

    def do_apply_merge(self):
        p = self.var_merge_out.get().strip().strip('"')
        if not p or not mswb._looks_like_merge_store(p):
            messagebox.showinfo(T("dlg.ok"), T("merge.tip.need_out"))
            return
        if not self._ensure_closed():
            return
        if not messagebox.askyesno(T("merge.apply.title"), T("merge.apply.msg", path=p)):
            return

        def job(log):
            return mswb.apply_merged_store(p, yes=True, log=log)

        def done(r):
            self.refresh_quick()
            messagebox.showinfo(T("merge.apply.ok_title"),
                                T("merge.apply.ok_msg", dest=r["dest"], files=r["files"]))

        self.run(job, T("merge.apply.run"), done)


# ---------------------------------------------------------------------------
# 一键页用的小工具
# ---------------------------------------------------------------------------
def fmt_time(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


def whiteboard_running():
    try:
        # 不按文本解码：tasklist 输出随系统代码页变化，只匹配 ASCII 进程名即可
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq WhiteboardWRT.exe", "/NH"],
                           capture_output=True, timeout=15,
                           creationflags=NO_WINDOW)
        return b"WhiteboardWRT" in (r.stdout or b"")
    except Exception:  # noqa: BLE001
        # 无法确认应用是否已退出时按“仍在运行”处理，避免在未确认关闭的情况下写入数据
        return True


def close_whiteboard():
    """结束白板进程，返回是否已退干净。"""
    try:
        subprocess.run(["taskkill", "/IM", "WhiteboardWRT.exe", "/F"],
                       capture_output=True, timeout=20, creationflags=NO_WINDOW)
    except Exception:  # noqa: BLE001
        pass
    for _ in range(20):
        if not whiteboard_running():
            return True
        time.sleep(0.3)
    return not whiteboard_running()


TASK_NAME = mswb.AUTO_TASK_NAME


def _decode_proc(r):
    raw = (r.stderr or r.stdout or b"")
    for enc in ("mbcs", "oem", "utf-8"):
        try:
            return raw.decode(enc, "replace").strip()
        except LookupError:
            continue
    return raw.decode("utf-8", "replace").strip()


def task_status():
    """Windows 计划任务是否已注册：优先看任务文件，读不到时再查询 schtasks。"""
    if os.name != "nt":
        return False
    try:
        tf = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                          "System32", "Tasks", TASK_NAME)
        if os.path.isfile(tf):
            return True
        if os.path.isdir(os.path.dirname(tf)):
            return False        # 任务目录可读且其中没有该任务
    except OSError:
        pass
    try:
        r = subprocess.run(["schtasks", "/Query", "/TN", TASK_NAME],
                           capture_output=True, timeout=15, creationflags=NO_WINDOW)
        return r.returncode == 0
    except Exception:  # noqa: BLE001
        return False


def task_command():
    """计划任务要执行的命令行：打包后的 exe 或当前 Python + 脚本，均带 --auto-backup。"""
    if getattr(sys, "frozen", False):
        return '"%s" --auto-backup' % sys.executable
    return '"%s" "%s" --auto-backup' % (sys.executable, os.path.abspath(__file__))


def schedule_args(settings, enabled=True):
    """构造创建计划任务的 schtasks 参数（按天/周/月）；未启用时返回 None。"""
    if not enabled:
        return None
    s = mswb._sanitize_settings(settings or {})
    mode = s["schedule_mode"]
    t = s["schedule_time"]
    if mode == "weekly":
        sched = ["/SC", "WEEKLY", "/MO", str(s["interval_weeks"]),
                 "/D", s["weekday"], "/ST", t]
    elif mode == "monthly":
        sched = ["/SC", "MONTHLY", "/MO", str(s["interval_months"]),
                 "/D", str(s["month_day"]), "/ST", t]
    else:
        sched = ["/SC", "DAILY", "/MO", str(s["interval_days"]), "/ST", t]
    return ["schtasks", "/Create", "/TN", TASK_NAME, "/TR", task_command(), "/F"] + sched


def apply_schedule(settings):
    """按设置注册或移除计划任务。失败抛出 RuntimeError(说明)；返回任务是否已注册。"""
    if os.name != "nt":
        if settings.get("auto_enabled"):
            raise RuntimeError("Windows Task Scheduler is unavailable on this system")
        return False
    if not settings.get("auto_enabled"):
        if task_status():
            r = subprocess.run(["schtasks", "/Delete", "/TN", TASK_NAME, "/F"],
                               capture_output=True, timeout=20, creationflags=NO_WINDOW)
            if r.returncode != 0:
                raise RuntimeError(_decode_proc(r) or ("exit %s" % r.returncode))
        return False
    args = schedule_args(settings, enabled=True)
    try:
        r = subprocess.run(args, capture_output=True, timeout=25, creationflags=NO_WINDOW)
    except Exception as e:  # noqa: BLE001
        raise RuntimeError(str(e)) from None
    if r.returncode != 0:
        raise RuntimeError(_decode_proc(r) or ("exit %s" % r.returncode))
    return task_status()


def _auto_backup_headless():
    """由计划任务调用的静默自动备份入口：备份 + 清理旧存档，结果追加到日志文件。"""
    logp = mswb.auto_backup_log_path()
    lines = []
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        r = mswb.run_auto_backup(progress=lambda m: lines.append("  " + str(m)))
        lines.insert(0, "[%s] OK: %s (%d files, %s)"
                     % (stamp, r["arc"], r["files"], mswb.human_size(r["bytes"])))
        code = 0
    except Exception as e:  # noqa: BLE001
        lines.insert(0, "[%s] FAILED: %s: %s" % (stamp, e.__class__.__name__, e))
        code = 1
    try:
        os.makedirs(os.path.dirname(logp), exist_ok=True)
        with open(logp, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    except OSError:
        pass
    return code


def list_local_backups():
    """默认备份目录里的所有存档，按时间从新到旧。目录优先，同名 zip 不重复列。"""
    root = mswb.default_out_dir()
    out, stems = [], set()
    if not os.path.isdir(root):
        return out
    try:
        names = os.listdir(root)
    except OSError:
        return out
    for n in names:
        p = os.path.join(root, n)
        low = n.lower()
        if not (low.startswith("mswb-backup-") or low.startswith("mswb-merged-")):
            continue
        if os.path.isdir(p) and os.path.isfile(os.path.join(p, mswb.MANIFEST_NAME)):
            kind = "目录"
            stems.add(os.path.splitext(n)[0].lower())
        elif n.lower().endswith(".zip"):
            kind = "zip"
        else:
            continue
        try:
            mt = int(os.stat(p).st_mtime)
        except OSError:
            continue
        files = bytes_ = 0
        if kind == "目录":
            try:
                with open(os.path.join(p, mswb.INDEX_NAME), encoding="utf-8") as f:
                    j = json.load(f)
                files, bytes_ = j.get("files", 0), j.get("bytes", 0)
            except Exception:  # noqa: BLE001
                pass
        else:
            try:
                with zipfile.ZipFile(p) as z:
                    for nm in z.namelist():
                        low_nm = nm.lower()
                        if (low_nm == mswb.INDEX_NAME
                                or low_nm.endswith("/" + mswb.INDEX_NAME)) and nm.count("/") <= 1:
                            j = json.loads(z.read(nm).decode("utf-8"))
                            files, bytes_ = j.get("files", 0), j.get("bytes", 0)
                            break
            except Exception:  # noqa: BLE001
                pass
        out.append({"path": p, "kind": kind, "mtime": mt, "files": files, "bytes": bytes_})
    out = [x for x in out
           if not (x["kind"] == "zip"
                   and os.path.splitext(os.path.basename(x["path"]))[0].lower() in stems)]
    out.sort(key=lambda x: x["mtime"], reverse=True)
    return out


# ---------------------------------------------------------------------------
# 供界面调用的动作
# ---------------------------------------------------------------------------
def export_any(path, outdir, log):
    """导出白板文件的全部可导出内容，返回生成的文件列表。"""
    stem = os.path.splitext(os.path.basename(path))[0]
    made = []
    wb = mswb.Whiteboard(path)
    ir = os.path.join(outdir, stem + ".board.json")
    with open(ir, "w", encoding="utf-8") as f:
        json.dump(wb.export_ir(), f, ensure_ascii=False, indent=1)
    made.append(ir)
    rep = os.path.join(outdir, stem + ".report.md")
    with open(rep, "w", encoding="utf-8") as f:
        f.write(mswb.render_report(wb.summary_info(), wb))
    made.append(rep)
    svg = wb.export_svg()
    if svg:
        sp = os.path.join(outdir, stem + ".svg")
        with open(sp, "w", encoding="utf-8") as f:
            f.write(svg)
        made.append(sp)
    txts = wb.text_content()
    if txts:
        tp = os.path.join(outdir, stem + ".strings.txt")
        with open(tp, "w", encoding="utf-8") as f:
            f.write("\n".join(txts))
        made.append(tp)
    for bid, kind, raw in wb.media():
        mp = os.path.join(outdir, mswb.media_export_name(stem, bid, kind))
        with open(mp, "wb") as f:
            f.write(raw)
        made.append(mp)
    return made


def export_svg_of(path, outdir, log):
    stem = os.path.splitext(os.path.basename(path))[0]
    out = os.path.join(outdir, stem + ".svg")
    svg = mswb.Whiteboard(path).export_svg()
    if not svg:
        return None
    with open(out, "w", encoding="utf-8") as f:
        f.write(svg)
    return out


def main():
    if "--auto-backup" in sys.argv[1:]:
        sys.exit(_auto_backup_headless())
    i18n.set_lang(i18n.load_lang())
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
