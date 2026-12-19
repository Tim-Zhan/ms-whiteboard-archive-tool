#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mswb_gui.py — MSWB 存档工具 图形界面
====================================
把 mswb.py 的能力包成窗口：备份 / 恢复 / 本地库解析 / 白板文件导出 / 迁移转换。
依赖：Python 3.8+ 自带 tkinter，无第三方包。
"""

import json
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
import zipfile
from tkinter import ttk, filedialog, messagebox

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mswb  # noqa: E402

APP_TITLE = "MSWB 存档工具"
SUB_TITLE = "本地数据 · 备份 / 校验 / 迁移"
FONT = ("Microsoft YaHei UI", 9)
FONT_B = ("Microsoft YaHei UI", 9, "bold")
FONT_T = ("Microsoft YaHei UI", 15, "bold")

DISCLAIMER = """使用须知 / 免责声明

1. 本工具是第三方开源工具，与微软（Microsoft）无关，未获其授权或背书；
   Microsoft Whiteboard 是微软的商标。

2. 本工具直接读写应用本地数据库（LevelDB）。任何直接改库的操作都有风险：
   Microsoft 不保证其接受第三方写入的数据，亦不保证升级或降级后的兼容性。

3. 本工具在每次写入前自动创建整库备份并核对文件数，不一致则中止；
   同时提供「恢复历史版本」与「创建还原点」两项回退机制。
   但备份的存在不构成数据可恢复的保证。
   建议另行保留多份独立存档，存放于不同磁盘或网络存储。

4. 使用前请自行确认对相关数据具有处理权限。因使用本工具造成的数据丢失、
   数据损坏、业务中断或其他后果，由使用者自行承担，作者不承担责任。

5. 本工具按“原样”（AS IS）提供，不附带任何明示或暗示的担保。
   如不同意上述条款，请勿使用。

如无异议，请选择「我已知悉」以继续。"""


def _ack_path():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, "MSWB-ArchiveTool", "disclaimer-ack.txt")


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_TITLE + " v" + mswb.VERSION)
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
        messagebox.showinfo("使用须知 / 免责声明", DISCLAIMER)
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
        st.configure("TNotebook.Tab", padding=(16, 8), font=FONT)
        st.configure("TButton", padding=(10, 5))
        st.configure("Accent.TButton", padding=(12, 6), font=FONT_B)
        st.configure("Title.TLabel", font=FONT_T)
        st.configure("Sub.TLabel", font=FONT)
        st.configure("Hint.TLabel", foreground="#5f6672")

    def _layout(self):
        head = tk.Frame(self, bg="#1f6feb", height=64)
        head.pack(fill="x")
        head.pack_propagate(False)
        tk.Label(head, text=APP_TITLE, font=FONT_T, bg="#1f6feb", fg="#ffffff").pack(
            side="left", padx=18, pady=(10, 0), anchor="n")
        tk.Label(head, text=SUB_TITLE, font=FONT, bg="#1f6feb", fg="#cfe0ff").pack(
            side="left", padx=(6, 0), pady=(16, 0), anchor="n")
        tk.Label(head, text="v" + mswb.VERSION, font=FONT, bg="#1f6feb",
                 fg="#cfe0ff").pack(side="right", padx=18)

        self.nb = ttk.Notebook(self)
        self.nb.pack(fill="both", expand=True, padx=10, pady=(8, 0))

        self.tab_quick = ttk.Frame(self.nb, padding=10)
        self.tab_backup = ttk.Frame(self.nb, padding=10)
        self.tab_store = ttk.Frame(self.nb, padding=10)
        self.tab_file = ttk.Frame(self.nb, padding=10)
        self.tab_conv = ttk.Frame(self.nb, padding=10)
        self.nb.add(self.tab_quick, text="概览")
        self.nb.add(self.tab_backup, text="高级 · 备份恢复")
        self.nb.add(self.tab_store, text="高级 · 本地库")
        self.nb.add(self.tab_file, text="高级 · 白板文件")
        self.nb.add(self.tab_conv, text="高级 · 迁移包")

        self._build_quick()
        self._build_backup()
        self._build_store()
        self._build_file()
        self._build_conv()

        self.bind_all("<Control-Tab>", self._next_tab)
        for _i in range(5):
            self.bind_all("<Alt-Key-%d>" % (_i + 1),
                          lambda e, i=_i: self.nb.select(i))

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
        self.prog = ttk.Progressbar(st, mode="indeterminate", length=180)
        self.prog.pack(side="right")
        self.status = ttk.Label(st, text="就绪", style="Hint.TLabel")
        self.status.pack(side="left")

    # ---------------- 工具方法 ----------------
    def w(self, msg, tag=None):
        self.log.insert("end", msg + "\n", tag or ())
        self.log.see("end")

    def _next_tab(self, event=None):
        n = len(self.nb.tabs())
        cur = self.nb.index(self.nb.select())
        self.nb.select((cur + 1) % n)
        return "break"

    def run(self, fn, label="处理中", done=None):
        if self.busy:
            messagebox.showinfo("请稍候", "当前仍有任务在执行，请等待完成。")
            return
        self.busy = True
        self.status.configure(text=label)
        self.prog.start(12)
        self.w("── %s ──" % label)

        def logfn(m):
            self.q.put(("log", m))

        def work():
            try:
                r = fn(logfn)
                self.q.put(("done", r, done))
            except Exception as e:  # noqa: BLE001
                self.q.put(("err", "%s: %s" % (e.__class__.__name__, e)))

        threading.Thread(target=work, daemon=True).start()

    def _poll(self):
        try:
            while True:
                item = self.q.get_nowait()
                if item[0] == "log":
                    self.w("· " + str(item[1]))
                elif item[0] == "done":
                    self.busy = False
                    self.prog.stop()
                    self.status.configure(text="就绪")
                    if item[2]:
                        try:
                            item[2](item[1])
                        except Exception as e:  # noqa: BLE001
                            self.w("✗ 界面回调异常：%s" % e)
                elif item[0] == "err":
                    self.busy = False
                    self.prog.stop()
                    self.status.configure(text="出错")
                    self.w("✗ " + item[1])
                    messagebox.showerror("操作失败", item[1])
        except queue.Empty:
            pass
        self.after(80, self._poll)

    # ---------------- ① 一键 ----------------
    def _build_quick(self):
        f = self.tab_quick
        tk.Label(f, text="Microsoft Whiteboard 存档管理", font=("Microsoft YaHei UI", 18, "bold"),
                 anchor="w").pack(fill="x")
        self.lbl_state = tk.Label(f, text="正在检查…", font=FONT, fg="#3a4250",
                                  justify="left", anchor="w")
        self.lbl_state.pack(fill="x", pady=(8, 16))

        grid = tk.Frame(f)
        grid.pack(fill="x")
        grid.columnconfigure(0, weight=1, uniform="q")
        grid.columnconfigure(1, weight=1, uniform="q")
        self._big_btn(grid, "① 保存存档",
                      "创建当前白板数据的完整存档。\n适用于重装、迁移或重大变更前。",
                      self.quick_backup, 0, 0, "#1f6feb")
        self._big_btn(grid, "② 还原存档",
                      "从历史存档中恢复白板数据。\n写入前自动创建备份。",
                      self.quick_restore, 0, 1, "#0b8f4d")
        self._big_btn(grid, "③ 导出迁移包",
                      "将最近一次存档打包为迁移文件，<br>输出至桌面。",
                      self.quick_pack, 1, 0, "#6a4bd8")
        self._big_btn(grid, "④ 导入迁移包",
                      "校验迁移文件后写入本机。<br>支持 .mswbpack、.zip 及存档目录。",
                      self.quick_import, 1, 1, "#b8621b")
        self._big_btn(grid, "⑤ 恢复历史版本",
                      "将数据恢复至指定历史状态。\n写入前自动创建备份。",
                      self.quick_rollback, 2, 0, "#8a3b3b")
        self._big_btn(grid, "⑥ 创建还原点",
                      "手动创建还原点，记录当前数据状态。\n可在 ⑤ 的列表中选择恢复。",
                      self.quick_mark, 2, 1, "#4a5568")

        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=(18, 0))
        ttk.Button(bar, text="刷新", command=self.refresh_quick).pack(side="left")
        ttk.Button(bar, text="打开存档目录",
                   command=lambda: self._open(mswb.default_out_dir())).pack(side="left", padx=8)
        ttk.Button(bar, text="关于本工具",
                   command=self._show_about).pack(side="left")
        ttk.Button(bar, text="兼容性检查",
                   command=self._show_doctor).pack(side="left", padx=8)

        ttk.Label(f, text="说明：Microsoft Whiteboard 未提供文件级导入/导出功能。本工具以整库快照方式"
                         "完成备份与迁移；跨设备使用时，请先 ③ 导出迁移包，再于目标设备 ④ 导入。",
                  style="Hint.TLabel", wraplength=940, justify="left").pack(anchor="w", pady=(16, 0))
        ttk.Label(f, text="本工具不提供存档合并功能。白板列表不存在于本地数据目录中，合并后的对象"
                         "无法被应用识别为独立白板；该功能已于 2.3.0 移除。",
                  style="Hint.TLabel", wraplength=940, justify="left").pack(anchor="w", pady=(4, 0))
        ttk.Label(f, text="本工具为第三方软件，与 Microsoft Corporation 无关联。写入前自动备份，"
                         "但仍建议保留多份独立存档。详见「关于本工具」中的免责声明。",
                  style="Hint.TLabel", wraplength=940, justify="left").pack(
            anchor="w", pady=(6, 0))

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
            messagebox.showinfo("无法打开", "%s\n%s" % (path, e))

    def _ensure_closed(self):
        """写入数据前确认白板应用已退出；应用在运行时询问是否立即关闭。"""
        if not whiteboard_running():
            return True
        if not messagebox.askyesno(
                "Microsoft Whiteboard 正在运行",
                "写入数据前需关闭 Microsoft Whiteboard。\n\n是否立即关闭？未保存的内容将丢失。"):
            return False
        if not close_whiteboard():
            messagebox.showwarning("无法关闭应用", "未能完全关闭，请手动关闭后重试。")
            return False
        return True

    def refresh_quick(self):
        stores = mswb.find_stores()
        baks = list_local_backups()
        if stores:
            line1 = "本机数据：%d 个库，共 %s" % (
                len(stores), mswb.human_size(sum(s["bytes"] for s in stores)))
        else:
            line1 = "未检测到本机白板数据（应用未启动或已卸载）"
        if baks:
            b = baks[0]
            line2 = "最近存档：%s（%d 个文件，%s）　共 %d 份" % (
                fmt_time(b["mtime"]), b["files"], mswb.human_size(b["bytes"]), len(baks))
        else:
            line2 = "尚无存档。请先执行 ① 保存存档。"
        rb = mswb.list_rollbacks()
        if rb:
            line3 = "可恢复的历史版本：%d 个，最近一次 %s（⑤ 恢复历史版本）" % (
                len(rb), rb[0]["when"][:16])
        else:
            line3 = "可恢复的历史版本：无（还原、导入前自动创建，⑥ 可手动创建）"
        self.lbl_state.configure(text=line1 + "\n" + line2 + "\n" + line3)

    def quick_backup(self):
        def job(log):
            arc, _z, idx = mswb.do_backup(make_zip=True, progress=log)
            v = mswb.do_verify(arc)
            return arc, idx, v

        def done(r):
            arc, idx, v = r
            self.refresh_quick()
            self.w("✓ 存档：%s（%d 个文件，%s）" % (arc, idx["files"],
                                                 mswb.human_size(idx["bytes"])))
            ok = not v["problems"]
            extra = ""
            if not ok:
                extra = "\n首个问题：%s %s" % (v["problems"][0][0], v["problems"][0][1])
                for kind, rel in v["problems"][:10]:
                    self.w("  ! %s：%s" % (kind, rel))
            msg = ("存档已创建：\n\n%s\n\n%d 个文件，%s\n校验结果：完好 %d，不符 %d，缺失 %d%s\n\n%s"
                   % (arc, idx["files"], mswb.human_size(idx["bytes"]),
                      v["ok"], v["bad"], v["missing"], extra,
                      "存档校验通过，可以使用。" if ok else "存档校验未通过，请勿使用，并将上述信息提交至项目 issue。"))
            if messagebox.askyesno("存档已创建", msg + "\n\n是否打开存档目录？"):
                self._open(arc)

        self.run(job, "正在创建存档", done)

    def _choose_backup(self, cands, title="选择要还原的存档"):
        top = tk.Toplevel(self)
        top.title("选择存档")
        top.transient(self)
        top.grab_set()
        ttk.Label(top, text=title + "（按时间倒序排列）", font=FONT_B).pack(
            anchor="w", padx=14, pady=(12, 4))
        lb = tk.Listbox(top, height=min(10, max(3, len(cands))), width=72, font=FONT,
                        activestyle="none")
        for c in cands:
            lb.insert("end", "%s    %s    %d 个文件" % (
                fmt_time(c["mtime"]), mswb.human_size(c["bytes"]), c["files"]))
        lb.selection_set(0)
        lb.pack(padx=14, pady=6, fill="both", expand=True)
        picked = {"i": None}

        def ok():
            sel = lb.curselection()
            picked["i"] = sel[0] if sel else 0
            top.destroy()

        bar = ttk.Frame(top)
        bar.pack(fill="x", padx=14, pady=(0, 12))
        ttk.Button(bar, text="取消", command=top.destroy).pack(side="right")
        ttk.Button(bar, text="确定", style="Accent.TButton", command=ok).pack(
            side="right", padx=8)
        lb.bind("<Double-Button-1>", lambda e: ok())
        top.wait_window()
        return picked["i"]

    def _apply(self, path, label):
        if not self._ensure_closed():
            return
        if not messagebox.askyesno(
                "确认" + label,
                "将使用以下存档替换本机数据：\n\n%s\n\n"
                "现有数据将被替换；替换前自动创建备份，可使用 ⑤ 恢复。是否继续？" % path):
            return

        def job(log):
            v = mswb.do_verify(path)
            if v["problems"]:
                raise RuntimeError("存档校验未通过（%d 项问题，如：%s：%s），已中止。"
                                   % (len(v["problems"]), v["problems"][0][0], v["problems"][0][1]))
            return mswb.do_restore(path, yes=True, progress=log)

        def done(res):
            self.refresh_quick()
            lines = ["%s\n　%d 个文件，复核 %d 一致 / %d 不符"
                     % (x["dest"], x["files"],
                        x.get("checked", 0) - x.get("bad", 0), x.get("bad", 0))
                     for x in res]
            messagebox.showinfo(label + "完成", "\n\n".join(lines) +
                                "\n\n请启动 Microsoft Whiteboard 确认结果。"
                                "如结果不符预期，可使用 ⑤ 恢复历史版本。")

        self.run(job, "正在" + label, done)

    def quick_restore(self):
        cands = list_local_backups()
        if not cands:
            messagebox.showinfo("无可用存档", "请先执行 ① 保存存档。")
            return
        if len(cands) == 1:
            c = cands[0]
        else:
            i = self._choose_backup(cands)
            if i is None:
                return
            c = cands[i]
        self._apply(c["path"], "还原")

    def quick_pack(self):
        cands = list_local_backups()
        if not cands:
            messagebox.showinfo("无可用存档", "请先执行 ① 保存存档。")
            return
        c = cands[0]
        desk = os.path.join(os.path.expanduser("~"), "Desktop")
        if not os.path.isdir(desk):
            desk = mswb.default_out_dir()
        out = os.path.join(desk, "白板存档-%s.mswbpack" % time.strftime("%Y%m%d-%H%M"))
        n = 1
        while os.path.exists(out):
            out = os.path.join(desk, "白板存档-%s(%d).mswbpack" % (time.strftime("%Y%m%d-%H%M"), n))
            n += 1

        def job(log):
            return mswb.do_pack(c["path"], out, progress=log)

        def done(p):
            messagebox.showinfo(
                "迁移包已导出",
                "文件路径：\n%s\n\n大小：%s\n\n在目标设备上运行本工具，执行 ④ 导入迁移包。"
                % (p, mswb.human_size(os.path.getsize(p))))

        self.run(job, "正在打包", done)

    def quick_import(self):
        src = messagebox.askyesnocancel(
            "选择导入来源",
            "是：选择迁移文件（.mswbpack / .zip）\n"
            "否：选择存档目录\n"
            "取消：终止操作")
        if src is None:
            return
        if src:
            p = filedialog.askopenfilename(
                title="选择迁移文件",
                filetypes=[("白板存档", "*.mswbpack"), ("压缩包", "*.zip"),
                           ("全部文件", "*.*")])
        else:
            p = filedialog.askdirectory(title="选择存档目录（需包含 index.json）")
        if not p:
            return
        self._apply(p, "导入")

    def _choose_rollback(self, groups):
        top = tk.Toplevel(self)
        top.title("恢复历史版本")
        top.transient(self)
        top.grab_set()
        tk.Label(top, text="每次写入数据前自动创建备份。\n按时间倒序排列，请选择要恢复的时间点。",
                 font=FONT_B, justify="left").pack(anchor="w", padx=14, pady=(12, 4))
        lb = tk.Listbox(top, height=min(10, max(3, len(groups))), width=76, font=FONT,
                        activestyle="none")
        for g in groups:
            lb.insert("end", "%s%s    %d 个库  %d 个文件  %s" % (
                g["when"][:16], "（手动还原点）" if g.get("manual") else "",
                len(g["items"]), g["files"], mswb.human_size(g["bytes"])))
        lb.selection_set(0)
        lb.pack(padx=14, pady=6, fill="both", expand=True)
        picked = {"i": None}

        def ok():
            sel = lb.curselection()
            picked["i"] = sel[0] if sel else 0
            top.destroy()

        bar = ttk.Frame(top)
        bar.pack(fill="x", padx=14, pady=(0, 12))
        ttk.Button(bar, text="取消", command=top.destroy).pack(side="right")
        ttk.Button(bar, text="恢复", style="Accent.TButton",
                   command=ok).pack(side="right", padx=8)
        lb.bind("<Double-Button-1>", lambda e: ok())
        top.wait_window()
        return picked["i"]

    def quick_mark(self):
        if whiteboard_running():
            if not messagebox.askyesno(
                    "Microsoft Whiteboard 正在运行",
                    "应用运行时数据可能正在写入，此时创建的还原点可能不完整。\n"
                    "建议先完全关闭应用。\n\n仍要继续？"):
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
                "还原点已创建",
                "已创建：%d 个库，共 %d 个文件，%s。\n\n"
                "恢复方式：⑤ 恢复历史版本 → 选择「%s（手动还原点）」\n"
                "（还原点位于 LocalState 目录，与当前数据同盘）"
                % (len(res), files, mswb.human_size(sum(r["bytes"] for r in res)), when))

        self.run(job, "正在创建还原点", done)

    def quick_rollback(self):
        groups = mswb.list_rollbacks()
        if not groups:
            messagebox.showinfo(
                "无可用的历史版本",
                "备份仅在写入操作前自动创建（② 还原、④ 导入）。\n\n"
                "本机暂无此类记录。\n"
                "如需立即创建，请执行 ① 保存存档 或 ⑥ 创建还原点。")
            return
        i = self._choose_rollback(groups)
        if i is None:
            return
        g = groups[i]
        if not self._ensure_closed():
            return
        if not messagebox.askyesno(
                "确认恢复",
                "将把本机数据恢复至 %s 的状态。\n\n"
                "· 当前数据将先备份，可再次恢复\n"
                "· 仅修改应用本地数据，不影响「文档\\MSWB-存档」中的存档" % g["when"][:16]):
            return

        def job(log):
            return mswb.do_rollback(g, yes=True, progress=log)

        def done(res):
            self.refresh_quick()
            lines = []
            bad = 0
            for x in res:
                lines.append("%s\n　%d 个文件，复核 %d 一致 / %d 不符"
                             % (x["dest"], x["files"],
                                x["checked"] - x["bad"], x["bad"]))
                bad += x["bad"]
            messagebox.showinfo(
                "恢复完成" if not bad else "恢复完成（部分文件校验不符）",
                "\n\n".join(lines) +
                "\n\n请启动 Microsoft Whiteboard 确认结果。如需其他版本，可再次执行 ⑤。")

        self.run(job, "正在恢复", done)

    def _show_doctor(self):
        def job(log):
            return mswb.doctor(progress=log)

        def done(r):
            lines = []
            for s in r["stores"]:
                lines.append("%s / %s" % (s["package"].split("_")[0], s["name"]))
                lines.append("　文件 %d（ldb %d），%s" % (s["files"], s["ldb"],
                                                    mswb.human_size(s["bytes"])))
                lines.append("　键 %s 个，比较器 %s" % (s["keys"], s["comparator"] or "未读取到"))
                if s["log"]:
                    lines.append("　日志 %s：%d 条，%s" % (
                        s["log"], s["log_records"],
                        "日志完整" if s["log_clean"] else "日志尾部不完整（按 LevelDB 规则丢弃截断记录）"))
                else:
                    lines.append("　日志：没有（不影响备份与还原）")
            vers = "、".join(sorted({v["version"] for v in r["versions"] if v["version"]})) or "未知"
            if r["warnings"]:
                body = "注意事项（%d 条）：\n\n%s" % (len(r["warnings"]),
                                                "\n".join("· " + w for w in r["warnings"]))
            else:
                body = "全部检查项正常。"
            messagebox.showinfo(
                "兼容性检查",
                "应用版本：%s\n已验证版本：%s\n\n%s\n\n%s"
                % (vers, r["tested"], "\n".join(lines) or "（未检测到白板数据）", body))

        self.run(job, "正在检查兼容性", done)

    def _show_about(self):
        top = tk.Toplevel(self)
        top.title("关于本工具")
        top.geometry("760x620")
        top.transient(self)
        txt = tk.Text(top, wrap="word", font=("Microsoft YaHei UI", 9),
                      bg="#ffffff", relief="flat", padx=14, pady=12)
        sb = ttk.Scrollbar(top, command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")
        txt.insert("end", ABOUT)
        txt.configure(state="disabled")
    # ---------------- ① 备份与恢复 ----------------
    def _build_backup(self):
        f = self.tab_backup
        ttk.Label(f, text="本机数据源", font=FONT_B, style="TLabel").pack(anchor="w")
        ttk.Label(f, text="应用的本地数据（LevelDB 库 + 图片资源）及磁盘上的 .whiteboard 文件。",
                  style="Hint.TLabel").pack(anchor="w", pady=(2, 6))

        cols = ("kind", "name", "size", "path")
        self.tv = ttk.Treeview(f, columns=cols, show="headings", height=8)
        for c, t, w in (("kind", "类型", 78), ("name", "名称", 215),
                        ("size", "大小", 82), ("path", "路径", 520)):
            self.tv.heading(c, text=t)
            self.tv.column(c, width=w, anchor="w", stretch=(c == "path"))
        self.tv.pack(fill="both", expand=True)

        bar = ttk.Frame(f)
        bar.pack(fill="x", pady=8)
        ttk.Button(bar, text="重新扫描", command=self.refresh_sources).pack(side="left")
        self.var_zip = tk.BooleanVar(value=True)
        ttk.Checkbutton(bar, text="同时打包成 zip", variable=self.var_zip).pack(side="left", padx=12)
        ttk.Button(bar, text="选择备份位置…", command=self.pick_backup_dir).pack(side="left")
        self.lbl_out = ttk.Label(bar, text=mswb.default_out_dir(), style="Hint.TLabel")
        self.lbl_out.pack(side="left", padx=8)
        ttk.Button(bar, text="立即备份", style="Accent.TButton",
                   command=self.do_backup).pack(side="right")

        ttk.Separator(f).pack(fill="x", pady=10)
        ttk.Label(f, text="恢复 / 校验", font=FONT_B).pack(anchor="w")
        ttk.Label(f, text="选择备份目录或 zip 文件，校验完整性后恢复至本机。",
                  style="Hint.TLabel").pack(anchor="w", pady=(2, 6))
        row = ttk.Frame(f)
        row.pack(fill="x")
        self.var_arc = tk.StringVar()
        ttk.Entry(row, textvariable=self.var_arc).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="浏览…", command=self.pick_archive).pack(side="left", padx=6)
        ttk.Button(row, text="校验", command=self.do_verify).pack(side="left")
        ttk.Button(row, text="恢复", command=self.do_restore).pack(side="left", padx=6)

    def refresh_sources(self):
        for i in self.tv.get_children():
            self.tv.delete(i)
        self.stores = mswb.find_stores()
        self.files = mswb.find_board_files()
        for s in self.stores:
            self.tv.insert("", "end", values=("本地库", s["package"] + "\\" + s["name"],
                                              mswb.human_size(s["bytes"]), s["path"]))
        for x in self.files:
            try:
                r = mswb.classify_board_file(x["path"])
                tag = {"native": "白板·原生", "synthetic": "白板·合成",
                       "container-only": "白板·空壳", "corrupt": "白板·损坏",
                       "not-fluid": "白板·非容器"}.get(r["verdict"], "白板文件")
            except Exception:  # noqa: BLE001
                tag = "白板文件"
            self.tv.insert("", "end", values=(tag, os.path.basename(x["path"]),
                                              mswb.human_size(x["size"]), x["path"]))
        msg = "找到 %d 个本地库、%d 个白板文件" % (len(self.stores), len(self.files))
        if mswb.FOREIGN_SKIPPED["count"]:
            msg += "（另有 %d 个 .zclboard 未收录）" % mswb.FOREIGN_SKIPPED["count"]
        self.status.configure(text=msg)

    def pick_backup_dir(self):
        d = filedialog.askdirectory(title="选择备份位置")
        if d:
            self.lbl_out.configure(text=d)

    def pick_archive(self):
        p = filedialog.askopenfilename(title="选择备份",
                                       filetypes=[("备份包", "*.zip"), ("目录内 manifest", "manifest.json"),
                                                  ("全部文件", "*.*")])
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
            self.w("✓ 备份完成：%s" % arc)
            self.w("  %d 个文件，%s" % (idx["files"], mswb.human_size(idx["bytes"])))
            if z:
                self.w("  压缩包：%s" % z)
            if messagebox.askyesno("存档已创建", "存档位置：\n%s\n\n是否打开该目录？" % arc):
                self._open(arc)

        self.run(job, "正在备份（数据量较大时可能耗时较长）", done)

    def do_verify(self):
        arc = self.var_arc.get().strip()
        if not arc:
            messagebox.showinfo("提示", "请先选择存档目录或 zip 文件。")
            return

        def job(log):
            return mswb.do_verify(arc)

        def done(r):
            msg = "条目 %d 个，共 %s\n完好 %d　不符 %d　缺失 %d" % (
                r["entries"], mswb.human_size(r["bytes"]), r["ok"], r["bad"], r["missing"])
            for k, rel in r["problems"][:10]:
                self.w("  ! %s：%s" % (k, rel))
            if r["problems"]:
                messagebox.showwarning("校验结果", msg + "\n\n有问题，详见日志。")
            else:
                messagebox.showinfo("校验结果", msg + "\n\n校验通过，存档完整。")

        self.run(job, "正在校验（逐个算 SHA-256）", done)

    def do_restore(self):
        arc = self.var_arc.get().strip()
        if not arc:
            messagebox.showinfo("提示", "请先选择存档目录或 zip 文件。")
            return
        if not self._ensure_closed():
            return
        if not messagebox.askyesno(
                "确认恢复",
                "恢复会用备份里的数据覆盖本机白板应用的本地库。\n\n"
                "· 请先完全退出 Microsoft Whiteboard（含任务栏托盘）\n"
                "· 现有数据将先另存为 .pre-restore-时间戳\n\n是否继续？"):
            return

        def job(log):
            return mswb.do_restore(arc, yes=True, force=False, progress=log)

        def done(r):
            lines = []
            bad = 0
            for x in r:
                self.w("✓ %s → %s（%d 个文件）" % (x["store"], x["dest"], x["files"]))
                lines.append("%s\n　%d 个文件，复核 %d 一致 / %d 不符"
                             % (x["dest"], x["files"],
                                x.get("checked", 0) - x.get("bad", 0), x.get("bad", 0)))
                bad += x.get("bad", 0)
            messagebox.showinfo(
                "恢复完成" if not bad else "恢复完成（部分文件校验不符）",
                "\n\n".join(lines) +
                "\n\n已恢复。若应用仍显示旧内容，请完全退出后重新启动；"
                "如结果不符预期，可使用 ⑤ 恢复历史版本。")

        self.run(job, "正在恢复", done)

    # ---------------- ② 本地库 ----------------
    def _build_store(self):
        f = self.tab_store
        ttk.Label(f, text="解析白板应用的本地库（只读）", font=FONT_B).pack(anchor="w")
        ttk.Label(f, text="本地库为 LevelDB：键值记录及一批以 X 开头的图片文件。"
                         "解析器为自行实现，不依赖 Microsoft DLL，且不修改原库。",
                  style="Hint.TLabel").pack(anchor="w", pady=(2, 8))

        row = ttk.Frame(f)
        row.pack(fill="x")
        ttk.Label(row, text="库目录：").pack(side="left")
        ttk.Button(row, text="刷新", width=8, command=self.fill_stores).pack(side="right")
        ttk.Button(row, text="浏览…", width=8, command=self.pick_store).pack(side="right", padx=6)
        self.var_store = tk.StringVar()
        self.cb_store = ttk.Combobox(row, textvariable=self.var_store)
        self.cb_store.pack(side="left", fill="x", expand=True, padx=6)

        row2 = ttk.Frame(f)
        row2.pack(fill="x", pady=8)
        ttk.Button(row2, text="只看统计", command=self.store_stats).pack(side="left")
        ttk.Button(row2, text="导出（键值 + 文本 + 图片资产）", style="Accent.TButton",
                   command=self.store_dump).pack(side="left", padx=8)
        ttk.Button(row2, text="打开导出目录", command=self.open_export_dir).pack(side="left")

        self.txt_store = tk.Text(f, height=18, wrap="word", font=("Consolas", 9),
                                 bg="#ffffff", relief="solid", borderwidth=1, padx=10, pady=8)
        self.txt_store.pack(fill="both", expand=True, pady=(6, 0))
        self.export_dir = None
        self.fill_stores()

    def fill_stores(self):
        vals = ["%s  |  %s" % (s["package"] + "\\" + s["name"], s["path"]) for s in mswb.find_stores()]
        self.cb_store["values"] = vals
        if vals and not self.var_store.get():
            self.var_store.set(vals[0])

    def pick_store(self):
        d = filedialog.askdirectory(title="选择 SURFACE-* 本地库目录")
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
            messagebox.showinfo("提示", "请选择有效的库目录。")
            return

        def job(log):
            kv = mswb.read_leveldb(p)
            return kv

        def done(kv):
            total = sum(len(v) for v in kv.values())
            sizes = sorted(((len(v), k.hex()) for k, v in kv.items()), reverse=True)[:10]
            lines = ["库目录：%s" % p,
                     "键数量：%d" % len(kv),
                     "值总字节：%s" % mswb.human_size(total),
                     "",
                     "最大的 10 条记录："]
            for n, k in sizes:
                lines.append("  %10s  key=%s" % (mswb.human_size(n), k))
            self.txt_store.delete("1.0", "end")
            self.txt_store.insert("end", "\n".join(lines))

        self.run(job, "正在读 LevelDB", done)

    def store_dump(self):
        p = self._store_path()
        if not os.path.isdir(p):
            messagebox.showinfo("提示", "请选择有效的库目录。")
            return

        def job(log):
            return mswb.do_dump(p, None, progress=log)

        def done(st):
            self.export_dir = st["out"]
            self.txt_store.delete("1.0", "end")
            self.txt_store.insert("end", json.dumps(st, ensure_ascii=False, indent=2)[:4000])
            messagebox.showinfo("导出完成", "已导出到：\n%s\n\n键 %d 个，文本 %d 条，图片资产 %d 个。"
                                % (st["out"], st["keys"], st["texts"], st["assets"]))

        self.run(job, "正在导出本地库（键值数量可能较多）", done)

    def open_export_dir(self):
        if self.export_dir and os.path.isdir(self.export_dir):
            self._open(self.export_dir)
        else:
            messagebox.showinfo("提示", "尚未导出，或目录不存在。")

    # ---------------- ③ 白板文件 ----------------
    def _build_file(self):
        f = self.tab_file
        ttk.Label(f, text="打开 .whiteboard 文件", font=FONT_B).pack(anchor="w")
        ttk.Label(f, text="Microsoft Whiteboard 未提供文件级导入/导出接口，磁盘上的 .whiteboard 文件需先行甄别。"
                         "本工具按结构判定它是原生容器、自造合成，还是空壳/损坏。",
                  style="Hint.TLabel").pack(anchor="w", pady=(2, 8))

        row = ttk.Frame(f)
        row.pack(fill="x")
        self.var_file = tk.StringVar()
        ttk.Entry(row, textvariable=self.var_file).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="浏览…", command=self.pick_board).pack(side="left", padx=6)

        row2 = ttk.Frame(f)
        row2.pack(fill="x", pady=8)
        ttk.Button(row2, text="格式甄别", style="Accent.TButton",
                   command=self.file_check).pack(side="left")
        ttk.Button(row2, text="结构明细", command=self.file_info).pack(side="left", padx=8)
        ttk.Button(row2, text="导出全部（JSON / 报告 / SVG）",
                   command=self.file_export).pack(side="left")
        ttk.Button(row2, text="渲染预览图", command=self.file_preview).pack(side="left", padx=8)
        ttk.Button(row2, text="重建 .whiteboard", command=self.file_rebuild).pack(side="left")

        self.txt_file = tk.Text(f, height=18, wrap="none", font=("Consolas", 9),
                                bg="#ffffff", relief="solid", borderwidth=1, padx=10, pady=8)
        sb = ttk.Scrollbar(f, command=self.txt_file.yview)
        self.txt_file.configure(yscrollcommand=sb.set)
        self.txt_file.pack(side="left", fill="both", expand=True, pady=(6, 0))
        sb.pack(side="right", fill="y", pady=(6, 0))

    def pick_board(self):
        p = filedialog.askopenfilename(
            title="选择白板文件",
            filetypes=[("微软白板", "*.whiteboard"), ("全部文件", "*.*")])
        if p:
            self.var_file.set(p)

    def _file(self):
        p = self.var_file.get().strip().strip('"')
        if not os.path.isfile(p):
            messagebox.showinfo("提示", "请选择有效的白板文件。")
            return None
        return p

    def file_check(self):
        p = self._file()
        if not p:
            return

        def job(log):
            return mswb.classify_board_file(p)

        def done(r):
            self.txt_file.delete("1.0", "end")
            self.txt_file.insert("end", "判定：%s\n\n" % r["verdict_text"])
            for e in r["evidence"]:
                self.txt_file.insert("end", "· %s\n" % e)
            if r["texts"]:
                self.txt_file.insert("end", "\n文本：%s\n" % " / ".join(r["texts"]))
            if r["verdict"] == "synthetic":
                self.txt_file.insert(
                    "end", "\n含义：结构合规，但画布对象不是应用导出的原生对象，"
                           "官方应用读不到它的几何。\n")
            self.w("甄别 %s → %s" % (os.path.basename(p), r["verdict"]))

        self.run(job, "正在甄别", done)

    def file_info(self):
        p = self._file()
        if not p:
            return

        def job(log):
            return mswb.Whiteboard(p).summary_info()

        def done(info):
            self.txt_file.delete("1.0", "end")
            self.txt_file.insert("end", json.dumps(info, ensure_ascii=False, indent=2))

        self.run(job, "正在分析", done)

    def file_export(self):
        p = self._file()
        if not p:
            return
        out = filedialog.askdirectory(title="导出到哪个文件夹")
        if not out:
            return

        def job(log):
            return export_any(p, out, log)

        def done(paths):
            self.w("✓ 导出 %d 个文件到 %s" % (len(paths), out))
            for x in paths:
                self.w("  " + x)
            if messagebox.askyesno("导出完成", "已导出 %d 个文件至：\n%s\n\n是否打开该目录？"
                                    % (len(paths), out)):
                self._open(out)

        self.run(job, "正在导出", done)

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
                messagebox.showinfo("预览", "这个文件没有可渲染的几何内容。")
                return
            self._open(png if png else svg)

        self.run(job, "正在生成预览", done)

    def file_rebuild(self):
        p = self._file()
        if not p or not p.lower().endswith(".whiteboard"):
            messagebox.showinfo("提示", "只有 .whiteboard 可以重建。")
            return
        out = filedialog.asksaveasfilename(title="另存为", defaultextension=".whiteboard",
                                           filetypes=[("微软白板", "*.whiteboard")])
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
            messagebox.showinfo("重建完成", "%s\n\n往返一致性：%s"
                                % (out, "通过（内容零丢失）" if same else "不一致，请提交反馈"))

        self.run(job, "正在重建", done)

    # ---------------- ④ 迁移包 ----------------
    def _build_conv(self):
        f = self.tab_conv
        ttk.Label(f, text="迁移包：将一台设备的白板状态迁移至另一台", font=FONT_B).pack(anchor="w")
        ttk.Label(f, text="应用未提供导出/导入入口，此处将整库快照打包为 .mswbpack："
                         "换机、重装或更换硬盘时，先展开校验，再写回本机。",
                  style="Hint.TLabel").pack(anchor="w", pady=(2, 10))

        box = ttk.LabelFrame(f, text="① 打包（源设备）", padding=10)
        box.pack(fill="x")
        r1 = ttk.Frame(box)
        r1.pack(fill="x")
        ttk.Label(r1, text="备份目录/zip：", width=12).pack(side="left")
        self.var_pack_src = tk.StringVar()
        ttk.Entry(r1, textvariable=self.var_pack_src).pack(side="left", fill="x", expand=True)
        ttk.Button(r1, text="使用上方所选备份", command=self.use_arc).pack(side="left", padx=6)
        ttk.Button(r1, text="浏览…", command=self.pick_archive_for_pack).pack(side="left")
        r2 = ttk.Frame(box)
        r2.pack(fill="x", pady=(8, 0))
        ttk.Button(r2, text="打包成 .mswbpack…", style="Accent.TButton",
                   command=self.do_pack).pack(side="left")
        ttk.Label(r2, text="包内含逐文件 SHA-256，可用于跨设备完整性验证",
                  style="Hint.TLabel").pack(side="left", padx=10)

        box2 = ttk.LabelFrame(f, text="② 展开（目标设备）", padding=10)
        box2.pack(fill="x", pady=12)
        r3 = ttk.Frame(box2)
        r3.pack(fill="x")
        ttk.Label(r3, text="迁移包：", width=12).pack(side="left")
        self.var_unpack_src = tk.StringVar()
        ttk.Entry(r3, textvariable=self.var_unpack_src).pack(side="left", fill="x", expand=True)
        ttk.Button(r3, text="浏览…", command=self.pick_pack).pack(side="left", padx=6)
        r4 = ttk.Frame(box2)
        r4.pack(fill="x", pady=(8, 0))
        ttk.Button(r4, text="展开并校验…", style="Accent.TButton",
                   command=self.do_unpack).pack(side="left")
        ttk.Label(r4, text="展开后逐个文件比对 SHA-256，全部通过后方可还原",
                  style="Hint.TLabel").pack(side="left", padx=10)

        tip = ("跨设备迁移步骤：\n"
               "1. 源设备：执行备份并导出 .mswbpack，复制至移动存储或网络位置。\n"
               "2. 目标设备：启动 Microsoft Whiteboard 一次以生成本地数据目录，随后完全关闭。\n"
               "3. 目标设备：展开并校验迁移包，确认「完好 N / 不符 0 / 缺失 0」后，在还原页执行还原。\n"
               "4. 重新启动 Microsoft Whiteboard 确认数据；写入前原数据将另存为 .pre-restore-时间戳。\n\n"
               "说明：本工具仅处理本地数据，不涉及云端内容。")
        ttk.Label(f, text=tip, style="Hint.TLabel", justify="left").pack(anchor="w", pady=10)

    def use_arc(self):
        p = self.var_arc.get().strip()
        if p:
            self.var_pack_src.set(p)

    def pick_archive_for_pack(self):
        p = filedialog.askopenfilename(
            title="选择备份（zip 或 manifest.json）",
            filetypes=[("备份 zip", "*.zip"), ("manifest.json", "manifest.json"),
                       ("全部文件", "*.*")])
        if not p:
            return
        if os.path.basename(p).lower() == "manifest.json":
            p = os.path.dirname(p)
        self.var_pack_src.set(p)

    def pick_pack(self):
        p = filedialog.askopenfilename(title="选择迁移包",
                                       filetypes=[("迁移包", "*.mswbpack"), ("全部文件", "*.*")])
        if p:
            self.var_unpack_src.set(p)

    def do_pack(self):
        arc = self.var_pack_src.get().strip().strip('"')
        if not arc:
            messagebox.showinfo("提示", "请先选择存档目录或 zip 文件。")
            return
        out = filedialog.asksaveasfilename(title="保存迁移包", defaultextension=".mswbpack",
                                           filetypes=[("迁移包", "*.mswbpack")])
        if not out:
            return

        def job(log):
            return mswb.do_pack(arc, out, progress=log)

        def done(p):
            self.w("✓ 迁移包：%s（%s）" % (p, mswb.human_size(os.path.getsize(p))))
            messagebox.showinfo("打包完成", "%s\n\n%s" % (p, mswb.human_size(os.path.getsize(p))))

        self.run(job, "正在打包", done)

    def do_unpack(self):
        pack = self.var_unpack_src.get().strip().strip('"')
        if not pack:
            messagebox.showinfo("提示", "请先选择 .mswbpack 文件。")
            return

        def job(log):
            return mswb.do_unpack(pack, progress=log)

        def done(r):
            root, v = r
            if root is None:
                messagebox.showwarning(
                    "校验未通过",
                    "完好 %d　不符 %d　缺失 %d\n\n迁移包不完整，本次展开内容已清除，请勿用于还原。"
                    % (v["ok"], v["bad"], v["missing"]))
                return
            msg = "展开到：%s\n\n完好 %d　不符 %d　缺失 %d" % (
                root, v["ok"], v["bad"], v["missing"])
            messagebox.showinfo("校验通过", msg + "\n\n可在「概览」页使用该目录执行还原。")
            self.var_arc.set(root)

        self.run(job, "正在展开并校验", done)

    # ---------------- 说明 ----------------


ABOUT = """MSWB 存档工具 v%s
Microsoft Whiteboard 本地数据备份与迁移工具

一、概述
   本工具用于 Microsoft Whiteboard（Windows 桌面版）本地数据的备份、还原与跨设备迁移。
   该应用未提供文件级导入/导出功能，因此本工具以整库快照方式工作：将应用数据目录
   完整复制为存档，或将存档完整写回应用数据目录。

二、功能
   ① 保存存档      将当前白板数据完整复制为存档，默认位置：文档\\MSWB-存档。
   ② 还原存档      从历史存档恢复数据；写入前自动创建备份。
   ③ 导出迁移包    将最近一次存档打包为 .mswbpack，输出至桌面。
   ④ 导入迁移包    校验迁移文件后写入本机；支持 .mswbpack、.zip 及存档目录。
   ⑤ 恢复历史版本  将数据恢复至指定历史状态；该操作本身亦创建备份。
   ⑥ 创建还原点    手动记录当前数据状态，可在 ⑤ 中选择恢复。

三、功能范围与限制
   1. 不支持单块白板的导出或导入。应用未开放该接口，数据以整库为单位。
   2. 不支持多份存档合并。白板列表不存储于本地数据目录，合并后的对象不会被应用
      识别为独立白板；该功能已于 2.3.0 移除。
   3. .whiteboard 文件仅用于结构分析与格式甄别，不导入应用。该格式由网页版白板使用，
      桌面版不读取。
   4. 不将 SVG 转换为可编辑墨迹。可通过 svg 命令导出为高分辨率 PNG，
      再经应用内「插入 → 图片」使用。

四、使用要求
   1. 数据目录：%%LOCALAPPDATA%%\\Packages\\ 下 Microsoft.Whiteboard 与
      Microsoft.Whiteboard.Optimized 两个包的 LocalState\\SURFACE-*.50 子目录。
      本工具对这些目录整体复制或替换。
   2. 写入前须完全退出 Microsoft Whiteboard，否则数据可能被占用或覆盖。
   3. 自动备份与还原点占用与原始数据相当的磁盘空间。

五、兼容性
   已验证版本：20.11214.5532.0、52.10201.5809.0。两者数据目录结构与存储格式一致，
   跨版本迁移与还原均已实测通过。应用升级后，建议先执行「兼容性检查」。

六、免责声明
   本工具为第三方开源软件，与 Microsoft Corporation 无关联，未获其授权或认可。
   Microsoft Whiteboard 为 Microsoft Corporation 的商标。
   工具直接替换应用数据目录，Microsoft 不保证其接受第三方写入的数据。
   写入前自动创建备份并提供还原机制，但不构成数据安全的保证。
   本软件按“原样”提供，不附任何明示或暗示担保；使用风险由使用者自行承担。

七、其他
   .zclboard 为另一款白板应用（本工具作者开发，支持 SVG 可编辑回环）的存档格式，
   与本工具无关，不读取、不备份、不转换。

八、命令行
   图形界面功能均可通过命令行完成：
     mswb scan | backup | verify | restore | rollback | mark | pack | unpack |
          dump | info | export | build | check | svg | selftest | doctor
""" % mswb.VERSION


# ---------------------------------------------------------------------------
# 一键页用的小工具
# ---------------------------------------------------------------------------
NO_WINDOW = 0x08000000 if os.name == "nt" else 0


def fmt_time(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


def whiteboard_running():
    try:
        r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq WhiteboardWRT.exe", "/NH"],
                           capture_output=True, text=True, timeout=15,
                           creationflags=NO_WINDOW)
        return "WhiteboardWRT" in (r.stdout or "")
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
    app = App()
    app.mainloop()


if __name__ == "__main__":
    main()
