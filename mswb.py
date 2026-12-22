#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mswb.py — Microsoft Whiteboard 白板存档工具（核心库 + 命令行）
==============================================================

不依赖任何第三方库（纯 Python 标准库，Python 3.8+）。

它围绕**官方白板应用唯一的数据面**工作：本地库（LevelDB 原生对象库 + 图片资产）。
官方应用没有任何文件式"导入/导出"，所以"把官方白板导出、再导回官方白板"在本工具里
= 整库快照（导出）+ 整库写回（导回），可跨机器搬运。

五件事：
  1) 备份 / 校验 / 恢复   本机微软白板应用的本地库与图片资产，SHA-256 逐文件校验、可回滚
  2) 融合两份存档         把两份白板库并成一份（同源就地复活 + 桶链拼接 / 异源改号隔离），
                          融合后图库同时列出双方全部白板、各自内容逐张可打开、可逐张删除，
                          删到只剩最后一张再删也不闪退（v2.6.5：融合后重算 GUID 引用计数）
  3) 迁移包               备份 + 白板文件 + 清单 → 单个 .mswbpack，另一台机器上校验后落地
  4) 解析本地库            自研 LevelDB 只读读取器：键/类名统计、资产还原、文本抢救
  5) 白板文件甄别          .whiteboard 到底是真 Fluid 容器、还是自己造的合成文件；结构树 / 往返重建

命令：
  mswb scan                              扫描本机白板数据源（含真伪初判）
  mswb backup  [-o DIR] [--zip]          全量备份
  mswb verify  ARCHIVE                   校验备份（SHA-256）
  mswb list    ARCHIVE                   列出备份内容
  mswb restore ARCHIVE [--yes] [--force] 恢复备份到本机应用目录
  mswb merge   A B [-o DIR] [--apply --yes] 融合两份存档（图库同时保留双方全部白板）
  mswb pack    ARCHIVE -o X.mswbpack     打成迁移包
  mswb unpack  X.mswbpack [-o DIR]       校验并展开迁移包
  mswb dump    [--store DIR] [-o DIR]    解析本地库 → JSONL / 资产 / 文本
  mswb check   FILE.whiteboard           甄别：真 Fluid 容器 / 自造合成 / 损坏
  mswb info    FILE.whiteboard           查看结构（节点、类型、媒体、文本）
  mswb export  FILE.whiteboard [-o DIR]  导出 JSON / 报告 / SVG / 字符串
  mswb build   IR.json -o OUT.whiteboard 由 JSON 重建 .whiteboard（无损往返）
  mswb svg     IN.svg -o OUT.png         把 SVG 渲染成高分辨率 PNG（给官方应用插入图片用）
  mswb selftest                          自检

设计原则：**只读**。除 restore / build / svg 的显式输出外，不改动任何原始数据。
.zclboard 属于另一款白板（同作者开发，补上了 SVG 可编辑回环），本工具一律不处理、不备份。
"""

import argparse
import base64
import contextlib
import ctypes
import glob
import gzip
import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from collections import Counter, OrderedDict
from urllib.parse import quote

TOOL = "MSWB 存档工具"
VERSION = "2.6.5"
MANIFEST_NAME = "manifest.json"
INDEX_NAME = "index.json"
ARCHIVE_TAG = "MSWB-Backup"

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    except Exception:
        pass


# =============================================================================
# 0. 通用工具
# =============================================================================
# 细粒度进度：核心操作通过 _prog(0..1, stage, i, n) 上报，GUI 在工作线程中
# 用 progress_reporter(cb) 设置回调，把阶段与百分比显示在进度条上。
_PROGRESS = threading.local()
SETTINGS_DIR_NAME = "MSWB-ArchiveTool"
SETTINGS_FILE_NAME = "settings.json"
AUTO_TASK_NAME = "MSWB-ArchiveTool-AutoBackup"
DEFAULT_KEEP = 10


@contextlib.contextmanager
def progress_reporter(cb):
    """在当前线程内设置细粒度进度回调 cb(fraction, stage, i, n)。"""
    old_cb = getattr(_PROGRESS, "cb", None)
    old_stack = getattr(_PROGRESS, "stack", None)
    old_last = getattr(_PROGRESS, "last", None)
    _PROGRESS.cb = cb
    _PROGRESS.stack = [(0.0, 1.0)]
    _PROGRESS.last = None
    try:
        yield
    finally:
        _PROGRESS.cb = old_cb
        _PROGRESS.stack = old_stack
        _PROGRESS.last = old_last


@contextlib.contextmanager
def _phase(start, end):
    """把内部上报的 0..1 进度映射到外层进度区间的 [start, end]。"""
    stack = getattr(_PROGRESS, "stack", None)
    if not stack:
        yield
        return
    p0, p1 = stack[-1]
    stack.append((p0 + (p1 - p0) * start, p0 + (p1 - p0) * end))
    try:
        yield
    finally:
        stack.pop()


def _prog(frac, stage, i=0, n=0):
    """上报进度；回调缺失或异常时静默忽略，绝不影响主流程。"""
    cb = getattr(_PROGRESS, "cb", None)
    if cb is None:
        return
    try:
        frac = max(0.0, min(1.0, float(frac)))
        stack = getattr(_PROGRESS, "stack", None) or [(0.0, 1.0)]
        p0, p1 = stack[-1]
        f = p0 + (p1 - p0) * frac
        key = (stage, int(f * 200))     # 每 0.5% 最多上报一次，避免几十万次入队
        if getattr(_PROGRESS, "last", None) == key:
            return
        _PROGRESS.last = key
        cb(f, stage, i, n)
    except Exception:  # noqa: BLE001
        pass


def settings_path():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, SETTINGS_DIR_NAME, SETTINGS_FILE_NAME)


WEEKDAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")


def default_settings():
    return {"auto_enabled": False, "schedule_mode": "daily", "schedule_time": "12:00",
            "interval_days": 1, "interval_weeks": 1, "interval_months": 1,
            "weekday": "MON", "month_day": 1,
            "keep_max": DEFAULT_KEEP, "last_auto": ""}


def _int_in_range(v, lo, hi, default):
    try:
        n = int(v)
        if lo <= n <= hi:
            return n
    except (TypeError, ValueError):
        pass
    return default


def _sanitize_settings(d):
    out = default_settings()
    if not isinstance(d, dict):
        return out
    if isinstance(d.get("auto_enabled"), bool):
        out["auto_enabled"] = d["auto_enabled"]
    mode = d.get("schedule_mode")
    if mode == "hourly":          # 旧版小时制已取消：迁移为每天一次
        mode = "daily"
    if mode in ("daily", "weekly", "monthly"):
        out["schedule_mode"] = mode
    t = d.get("schedule_time")
    if isinstance(t, str) and re.match(r"^([01]\d|2[0-3]):[0-5]\d$", t):
        out["schedule_time"] = t
    out["interval_days"] = _int_in_range(d.get("interval_days"), 1, 365,
                                         out["interval_days"])
    out["interval_weeks"] = _int_in_range(d.get("interval_weeks"), 1, 52,
                                          out["interval_weeks"])
    out["interval_months"] = _int_in_range(d.get("interval_months"), 1, 12,
                                           out["interval_months"])
    if d.get("weekday") in WEEKDAYS:
        out["weekday"] = d["weekday"]
    out["month_day"] = _int_in_range(d.get("month_day"), 1, 28, out["month_day"])
    out["keep_max"] = _int_in_range(d.get("keep_max"), 0, 999, out["keep_max"])
    if isinstance(d.get("last_auto"), str):
        out["last_auto"] = d["last_auto"]
    return out


def load_settings():
    """读取用户设置（语言、自动备份、保留数量）；缺失或损坏时回退默认值。"""
    try:
        with open(settings_path(), encoding="utf-8") as f:
            return _sanitize_settings(json.load(f))
    except (OSError, ValueError):
        return default_settings()


def save_settings(patch=None):
    """合并保存设置；保留 settings.json 中其它模块写入的字段（如界面语言 lang）。"""
    raw = {}
    try:
        with open(settings_path(), encoding="utf-8") as f:
            old = json.load(f)
        if isinstance(old, dict):
            raw.update(old)
    except (OSError, ValueError):
        pass
    merged = dict(raw)
    if isinstance(patch, dict):
        merged.update(patch)
    clean = _sanitize_settings(merged)
    out = dict(merged)
    out.pop("interval_hours", None)          # 旧版小时制字段，迁移后移除
    for k, v in clean.items():
        out[k] = v
    p = settings_path()
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)
    return clean


def list_archives(out_root=None):
    """列出输出目录里的存档（目录与同名 zip 合为一项），按名称（即时间戳）从新到旧。"""
    out_root = out_root or default_out_dir()
    groups = {}
    if not out_root or not os.path.isdir(out_root):
        return []
    try:
        names = os.listdir(out_root)
    except OSError:
        return []
    for n in names:
        low = n.lower()
        is_zip = low.endswith(".zip")
        stem = n[:-4] if is_zip else n
        if not stem.lower().startswith(ARCHIVE_TAG.lower() + "-"):
            continue
        p = os.path.join(out_root, n)
        if is_zip:
            if not os.path.isfile(p):
                continue
        elif not os.path.isdir(p):
            continue
        g = groups.setdefault(stem, {"name": stem, "dir": None, "zip": None, "mtime": 0})
        if is_zip:
            g["zip"] = p
        else:
            g["dir"] = p
        try:
            g["mtime"] = max(g["mtime"], int(os.stat(p).st_mtime))
        except OSError:
            pass
    def _key(g):
        m = re.match(r"^%s-(\d{8}-\d{6})(?:-(\d+))?$" % re.escape(ARCHIVE_TAG), g["name"], re.I)
        if m:
            return (m.group(1), int(m.group(2) or 1))
        return ("", 0)

    return sorted(groups.values(), key=_key, reverse=True)


def prune_archives(out_root=None, keep=None, log=None, protect=None):
    """只保留最新的 keep 份存档，其余（目录与同名 zip）一并删除；keep<=0 表示不限制。

    protect 指定的存档（通常是刚创建的那一份）永远不会被删除。
    """
    out_root = out_root or default_out_dir()
    if keep is None:
        keep = load_settings().get("keep_max", DEFAULT_KEEP)
    try:
        keep = int(keep)
    except (TypeError, ValueError):
        keep = DEFAULT_KEEP
    if keep <= 0:
        return []
    log = log or (lambda m: None)
    prot = os.path.normcase(os.path.abspath(protect)) if protect else None
    removed = []
    kept = 0
    for a in list_archives(out_root):
        paths = [p for p in (a["dir"], a["zip"]) if p]
        if prot and any(os.path.normcase(os.path.abspath(p)) == prot for p in paths):
            kept += 1
            continue
        if kept < keep:
            kept += 1
            continue
        ok = True
        for p in paths:
            try:
                if os.path.isdir(p):
                    shutil.rmtree(p)
                else:
                    os.remove(p)
            except OSError as e:
                ok = False
                log("! 无法删除旧存档 %s（%s）" % (p, e))
        if ok:
            removed.append(a["name"])
    if removed:
        log("保留策略：最多保留 %d 份存档，已清理最旧的 %d 份（%s）"
            % (keep, len(removed), "、".join(removed[:5])))
    return removed


def auto_backup_log_path():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, SETTINGS_DIR_NAME, "auto-backup.log")


def run_auto_backup(progress=None, keep=None):
    """按当前设置执行一次自动备份并应用保留数量，返回结果字典。"""
    log = progress or (lambda m: None)
    s = load_settings()
    keep_val = s.get("keep_max", DEFAULT_KEEP) if keep is None else keep
    arc, zpath, idx = do_backup(make_zip=True, progress=log, keep_max=keep_val)
    when = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        save_settings({"last_auto": when})
    except OSError:
        pass
    return {"arc": arc, "zip": zpath, "files": idx.get("files", 0),
            "bytes": idx.get("bytes", 0), "when": when, "keep_max": keep_val}

def human_size(n):
    n = float(n)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return ("%.0f %s" % (n, unit)) if unit == "B" else ("%.1f %s" % (n, unit))
        n /= 1024.0


def now_stamp():
    return time.strftime("%Y%m%d-%H%M%S")


def ensure_dir(p):
    if p and not os.path.isdir(p):
        os.makedirs(p, exist_ok=True)
    return p


def sha256_file(path, bufsize=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(bufsize)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def rel_posix(path, root):
    return os.path.relpath(path, root).replace("\\", "/")


def media_export_name(stem, bid, kind):
    """媒体导出文件名：blob id 仅保留安全字符，避免把文件写到目标目录之外。"""
    tag = re.sub(r"[^0-9A-Za-z_.-]", "_", str(bid or "blob"))[:8].strip(".") or "blob"
    return "%s-%s.%s" % (os.path.basename(str(stem)), tag, kind)


def default_out_dir():
    return os.path.join(os.path.expanduser("~"), "Documents", "MSWB-存档")


def _read_shared(path):
    """以共享方式读取被占用的文件（LevelDB 正在写入时也能读）。"""
    GENERIC_READ = 0x80000000
    FILE_SHARE_ALL = 0x00000001 | 0x00000002 | 0x00000004
    OPEN_EXISTING = 3
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = ctypes.c_void_p
    h = k32.CreateFileW(ctypes.c_wchar_p(path), GENERIC_READ, FILE_SHARE_ALL,
                        None, OPEN_EXISTING, 0x80, None)
    if h in (None, ctypes.c_void_p(-1).value, 0xFFFFFFFFFFFFFFFF):
        raise OSError(ctypes.get_last_error(), "CreateFileW failed", path)
    try:
        chunks = []
        buf = ctypes.create_string_buffer(1 << 20)
        read = ctypes.c_ulong(0)
        while True:
            ok = k32.ReadFile(ctypes.c_void_p(h), buf, len(buf),
                              ctypes.byref(read), None)
            if not ok:
                raise OSError(ctypes.get_last_error(), "ReadFile failed", path)
            if read.value == 0:
                break
            chunks.append(buf.raw[: read.value])
        return b"".join(chunks)
    finally:
        k32.CloseHandle(ctypes.c_void_p(h))


def copy_any(src, dst):
    """复制文件；被独占占用时改用共享读取。返回 (ok, note)。"""
    ensure_dir(os.path.dirname(dst))
    try:
        shutil.copy2(src, dst)
        return True, ""
    except Exception as e1:
        try:
            data = _read_shared(src)
            with open(dst, "wb") as f:
                f.write(data)
            try:
                st = os.stat(src)
                os.utime(dst, (st.st_atime, st.st_mtime))
            except Exception:
                pass
            return True, "shared-read"
        except Exception as e2:
            return False, "%s / %s" % (e1.__class__.__name__, e2.__class__.__name__)


# =============================================================================
# 1. 数据源发现
# =============================================================================
PACKAGE_PATTERNS = (
    "Microsoft.Whiteboard_8wekyb3d8bbwe",
    "Microsoft.Whiteboard.Optimized_8wekyb3d8bbwe",
)

BOARD_EXTS = (".whiteboard",)
# 另一款白板（同作者开发，补了 SVG 可编辑回环）的存档扩展名：明确不管，只统计跳过数量
FOREIGN_EXTS = (".zclboard",)
FOREIGN_SKIPPED = {"count": 0, "samples": []}


def packages_root():
    return os.path.join(os.environ.get("LOCALAPPDATA", ""), "Packages")


# 实际跑过完整流程（备份 / 还原 / 换机迁移 / 回退）的版本。
# 两个版本之间的存储结构一致：都是 LocalState 下的 SURFACE-*.50 LevelDB 库。
TESTED_VERSIONS = ("20.11214.5532.0", "52.10201.5809.0")
TESTED_VERSION = TESTED_VERSIONS[-1]


def find_stores(fallback=True):
    """返回本机微软白板应用的本地数据目录。

    正常情况是 LocalState 下的 SURFACE-* 子目录；仅当某个 LocalState 里没有任何
    SURFACE-* 目录时，fallback=True 才接受“看着像 LevelDB 库”的目录（打上
    nonstandard 标记）。同一目录里同时存在标准库与其它 LevelDB 副本时只看标准库，
    避免把实验性副本误当成本地库。
    """
    out = []
    root = packages_root()
    if not root or not os.path.isdir(root):
        return out
    for pkg in sorted(os.listdir(root)):
        if pkg not in PACKAGE_PATTERNS and not pkg.lower().startswith("microsoft.whiteboard"):
            continue
        base = os.path.join(root, pkg, "LocalState")
        if not os.path.isdir(base):
            continue
        try:
            names = sorted(os.listdir(base))
        except OSError:
            continue
        names = [n for n in names
                 if os.path.isdir(os.path.join(base, n))
                 and not any(tag in n.lower() for tag in BACKUP_TAGS)]
        has_std = any(re.match(r"^SURFACE-[\d.]+$", n, re.I) for n in names)
        for name in names:
            d = os.path.join(base, name)
            std = bool(re.match(r"^SURFACE-[\d.]+$", name, re.I))
            if not std and not (fallback and not has_std and _looks_like_store(d)):
                continue
            files = [f for f in os.listdir(d) if os.path.isfile(os.path.join(d, f))]
            ldb = [f for f in files if f.lower().endswith(".ldb")]
            out.append({
                "package": pkg,
                "name": name,
                "path": d,
                "ldb_count": len(ldb),
                "nonstandard": not std,
                "bytes": sum(os.path.getsize(os.path.join(d, f)) for f in files),
            })
    return out


def _version_from_name(name):
    for p in name.split("_")[1:]:
        if re.fullmatch(r"\d+(\.\d+){2,3}", p):
            return p
    return ""


def _version_map():
    """从 WindowsApps 目录名里取“家族名 → 版本”。取不到就返回空表。"""
    m = {}
    base = os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "WindowsApps")
    try:
        names = os.listdir(base)
    except OSError:
        return m
    for n in names:
        if not n.lower().startswith("microsoft.whiteboard"):
            continue
        fam = n.split("_")[0].lower()
        ver = _version_from_name(n)
        if ver:
            m[fam] = ver
    return m


def app_versions():
    """本机装着的微软白板包与版本号。"""
    out = []
    root = packages_root()
    if not root or not os.path.isdir(root):
        return out
    vmap = _version_map()
    for pkg in sorted(os.listdir(root)):
        if not pkg.lower().startswith("microsoft.whiteboard"):
            continue
        fam = pkg.split("_")[0].lower()
        out.append({"package": pkg, "version": vmap.get(fam) or _version_from_name(pkg)})
    return out


def leveldb_comparator(dbdir):
    """从 MANIFEST 里读出 LevelDB 用的比较器名字。"""
    try:
        names = [n for n in os.listdir(dbdir) if n.upper().startswith("MANIFEST")]
    except OSError:
        return None
    for n in names:
        try:
            with open(os.path.join(dbdir, n), "rb") as f:
                head = f.read(8192)
        except OSError:
            continue
        m = re.search(rb"[A-Za-z][A-Za-z0-9_.]{4,48}Comparator", head)
        if m:
            return m.group(0).decode("ascii", "replace")
    return None


def _is_en(lang):
    return str(lang or "").lower().startswith("en")


def _pick(lang, zh, en):
    return en if _is_en(lang) else zh


def doctor(progress=None, lang="zh-CN"):
    """兼容性自检：换版本前后先跑这个，看工具还能不能认这套数据。"""
    log = progress or (lambda m: None)
    res = {"versions": app_versions(), "stores": [], "warnings": [],
           "tested": " / ".join(TESTED_VERSIONS),
           "tested_list": list(TESTED_VERSIONS)}
    tr = lambda zh, en: _pick(lang, zh, en)
    vers = {v["version"] for v in res["versions"] if v["version"]}
    if not res["versions"]:
        res["warnings"].append(tr(
            "未检测到 Microsoft Whiteboard 应用包：可能未安装，或包名、安装方式发生变化",
            "No Microsoft Whiteboard app package detected: it may not be installed, "
            "or the package name / install method changed"))
    elif vers and not (vers & set(TESTED_VERSIONS)):
        res["warnings"].append(tr(
            "当前版本为 %s；已完成全流程验证的版本为 %s。若存储结构未变，通常仍可使用。"
            "请检查以下读数：库能读取且存在 .ldb 文件"
            % ("/".join(sorted(vers)), "、".join(TESTED_VERSIONS)),
            "Current version is %s; fully verified versions are %s. If the storage layout is "
            "unchanged it usually still works. Check the readings below: stores are readable "
            "and contain .ldb files" % ("/".join(sorted(vers)), ", ".join(TESTED_VERSIONS))))

    stores = find_stores()
    if not stores:
        res["warnings"].append(tr(
            "未找到本地库目录：该版本可能变更了存储位置或方式，请勿备份或覆盖，"
            "并将以下信息提交至项目 issue",
            "No local store folder found: this version may have changed where or how data is "
            "stored. Do not back up or overwrite; report the information below as a project issue"))
    ndoc = len(stores) or 1
    for di, s in enumerate(stores, 1):
        _prog((di - 0.5) / ndoc, "check", di, ndoc)
        log(tr("检查 %s / %s …", "Checking %s / %s …") % (s["package"], s["name"]))
        item = {"package": s["package"], "name": s["name"], "path": s["path"],
                "files": len([f for f in os.listdir(s["path"])
                              if os.path.isfile(os.path.join(s["path"], f))]),
                "ldb": s["ldb_count"], "bytes": s["bytes"],
                "nonstandard": s.get("nonstandard", False)}
        try:
            kv, seq = read_leveldb(s["path"], with_seq=True)
            item["keys"], item["max_seq"] = len(kv), seq
        except Exception as e:  # noqa: BLE001
            item["keys"], item["max_seq"] = None, None
            res["warnings"].append(tr(
                "%s 读不出来（%s）：存储格式可能变了，备份仍可用" % (s["name"], e),
                "%s could not be read (%s): the storage format may have changed; "
                "backup still works" % (s["name"], e)))
        logname = pick_log(s["path"])
        item["log"] = logname
        if logname:
            recs, clean = journal_scan(os.path.join(s["path"], logname))
            item["log_records"], item["log_clean"] = recs, clean
            if not clean:
                res["warnings"].append(tr(
                    "%s 的日志尾部存在不完整记录（可能由上次异常退出导致）；"
                    "读取时将按 LevelDB 规则忽略不完整记录" % s["name"],
                    "%s has an incomplete record at the end of its log (possibly from an "
                    "abnormal exit); incomplete records are ignored per LevelDB rules "
                    "when reading" % s["name"]))
        else:
            item["log_records"], item["log_clean"] = 0, True
            res["warnings"].append(tr(
                "%s 没有 .log 文件（数据均在 .ldb 中）：不影响备份与还原" % s["name"],
                "%s has no .log file (all data is in .ldb): backup and restore are not "
                "affected" % s["name"]))
        mst = manifest_state(s["path"])
        item["manifest_log"] = (mst or {}).get("log_number")
        if not mst:
            res["warnings"].append(tr(
                "%s 的 MANIFEST 无法解析：仅可使用整库替换，请勿手工修改数据库" % s["name"],
                "%s: MANIFEST cannot be parsed; only full-store replacement works — "
                "do not edit the database by hand" % s["name"]))
        comp = leveldb_comparator(s["path"])
        item["comparator"] = comp
        if comp and "Bytewise" not in comp:
            res["warnings"].append(tr(
                "%s 使用了非字节序比较器 %s：键值读取结果可能不准确，仅可使用整库替换"
                % (s["name"], comp),
                "%s uses a non-bytewise comparator %s: key-value reads may be inaccurate; "
                "only full-store replacement works" % (s["name"], comp)))
        if item["nonstandard"]:
            res["warnings"].append(tr(
                "%s 不符合 SURFACE-* 命名规则，系按兜底规则识别，请确认其确为白板的本地库"
                % s["name"],
                "%s does not follow the SURFACE-* naming rule and was recognized by the "
                "fallback rule; confirm it really is a Whiteboard local store" % s["name"]))
        res["stores"].append(item)
    _prog(1.0, "done")
    return res


def find_board_files(roots=None, max_depth=4, limit=2000):
    """在常见目录里找 .whiteboard 文件；.zclboard 只计数，不收录。"""
    if roots is None:
        home = os.path.expanduser("~")
        roots = [
            os.path.join(home, "OneDrive", "Whiteboards"),
            os.path.join(home, "OneDrive"),
            os.path.join(home, "Desktop"),
            os.path.join(home, "Documents"),
            os.path.join(home, "Downloads"),
        ]
    found, seen = [], set()
    FOREIGN_SKIPPED["count"] = 0
    FOREIGN_SKIPPED["samples"] = []
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        base_depth = root.rstrip("\\/").count(os.sep)
        for dirpath, dirnames, filenames in os.walk(root):
            depth = dirpath.count(os.sep) - base_depth
            if depth >= max_depth:
                dirnames[:] = []
            dirnames[:] = [d for d in dirnames
                           if d.lower() not in ("appdata", "node_modules", ".git", "$recycle.bin")
                           and not d.lower().startswith("mswb-backup-")
                           and ".pre-restore-" not in d.lower()
                           and not d.lower().endswith(".mswbpack")]
            if (os.path.isfile(os.path.join(dirpath, MANIFEST_NAME))
                    and os.path.isfile(os.path.join(dirpath, INDEX_NAME))):
                dirnames[:] = []          # 存档目录或已展开的迁移包，不作为白板来源
                continue
            for fn in filenames:
                low = fn.lower()
                if low.endswith(FOREIGN_EXTS):
                    FOREIGN_SKIPPED["count"] += 1
                    if len(FOREIGN_SKIPPED["samples"]) < 5:
                        FOREIGN_SKIPPED["samples"].append(os.path.join(dirpath, fn))
                    continue
                if low.endswith(BOARD_EXTS):
                    p = os.path.join(dirpath, fn)
                    key = p.lower()
                    if key in seen:
                        continue
                    seen.add(key)
                    try:
                        st = os.stat(p)
                        found.append({"path": p, "size": st.st_size, "mtime": int(st.st_mtime)})
                    except OSError:
                        pass
                    if len(found) >= limit:
                        return found
    return found


def find_onedrive_whiteboards():
    home = os.path.expanduser("~")
    cands = [os.path.join(home, "OneDrive", "Whiteboards"),
             os.path.join(home, "OneDrive - 个人", "Whiteboards")]
    return [c for c in cands if os.path.isdir(c)]


# =============================================================================
# 2. LevelDB 只读读取器（纯 Python）
# =============================================================================
def _varint(b, i):
    r = 0
    s = 0
    while True:
        c = b[i]
        i += 1
        r |= (c & 0x7F) << s
        if not c & 0x80:
            return r, i
        s += 7


def snappy_decompress(b):
    """snappy raw 解压（LevelDB block 压缩类型 1）。"""
    n, i = _varint(b, 0)
    out = bytearray()
    blen = len(b)
    while i < blen:
        tag = b[i]
        i += 1
        t = tag & 3
        if t == 0:
            ln = tag >> 2
            if ln < 60:
                ln += 1
            else:
                nb = ln - 59
                ln = int.from_bytes(b[i:i + nb], "little") + 1
                i += nb
            out += b[i:i + ln]
            i += ln
        else:
            if t == 1:
                ln = 4 + ((tag >> 2) & 7)
                off = ((tag >> 5) << 8) | b[i]
                i += 1
            elif t == 2:
                ln = (tag >> 2) + 1
                off = int.from_bytes(b[i:i + 2], "little")
                i += 2
            else:
                ln = (tag >> 2) + 1
                off = int.from_bytes(b[i:i + 4], "little")
                i += 4
            start = len(out) - off
            if start < 0:
                raise ValueError("snappy: bad offset")
            if off >= ln:
                out += out[start:start + ln]
            else:
                for k in range(ln):
                    out.append(out[start + k])
    return bytes(out[:n])


def _block_entries(data):
    n = len(data)
    if n < 5:
        return
    nr = struct.unpack("<I", data[-4:])[0]
    limit = n - 4 - 4 * nr
    if limit <= 0:
        return
    i, key = 0, b""
    while i < limit:
        shared, i = _varint(data, i)
        nonshared, i = _varint(data, i)
        vlen, i = _varint(data, i)
        key = key[:shared] + data[i:i + nonshared]
        i += nonshared
        val = data[i:i + vlen]
        i += vlen
        yield key, val


def _read_block(f, off, size):
    f.seek(off)
    data = f.read(size)          # 注意：BlockHandle.size 不含 5 字节 trailer
    trailer = f.read(5)
    ctype = trailer[0] if trailer else 0
    if ctype == 1:
        data = snappy_decompress(data)
    elif ctype != 0:
        raise ValueError("unsupported compression %d" % ctype)
    return data


MAGIC = 0xdb4775248b80fb57


def iter_sstable(path):
    with open(path, "rb") as f:
        f.seek(-48, os.SEEK_END)
        footer = f.read(48)
        if len(footer) != 48 or struct.unpack("<Q", footer[-8:])[0] != MAGIC:
            raise ValueError("不是 LevelDB SSTable：%s" % os.path.basename(path))
        i = 0
        _mo, i = _varint(footer, i)
        _ms, i = _varint(footer, i)
        io, i = _varint(footer, i)
        isz, i = _varint(footer, i)
        for _key, handle in _block_entries(_read_block(f, io, isz)):
            h = 0
            o, h = _varint(handle, h)
            s, h = _varint(handle, h)
            for k, v in _block_entries(_read_block(f, o, s)):
                yield k, v


def iter_journal(path):
    with open(path, "rb") as f:
        data = f.read()
    BS = 32768
    pos, buf = 0, b""
    while pos < len(data):
        blk = data[pos:pos + BS]
        pos += BS
        i = 0
        while i + 7 <= len(blk):
            length = int.from_bytes(blk[i + 4:i + 6], "little")
            typ = blk[i + 6]
            if typ == 0 and length == 0:
                break
            rec = blk[i + 7:i + 7 + length]
            if typ == 1:
                if rec:
                    yield rec
                buf = b""
            elif typ == 2:
                buf = rec
            elif typ == 3:
                buf += rec
            elif typ == 4:
                buf += rec
                yield buf
                buf = b""
            i += 7 + length


def read_leveldb(dbdir, with_seq=False):
    """读取整个库，返回 {user_key: value}（按 seq 取最新，跳过删除标记）。"""
    best = {}
    mst = manifest_state(dbdir)
    files = sorted(f for f in os.listdir(dbdir) if f.lower().endswith((".ldb", ".sst")))
    if mst and mst.get("file_edits") and mst.get("clean"):
        # 只读 MANIFEST 里仍然有效的表文件：磁盘上残留的过期/未入清单的 .ldb 不参与读取
        live = mst.get("live_files") or set()
        files = [f for f in files if _file_no(f) in live]
    log_min = mst["log_number"] if mst else None
    prev = mst["prev_log_number"] if mst else 0
    log_files = []
    for name in sorted(f for f in os.listdir(dbdir) if f.lower().endswith(".log")):
        if mst:
            no = _file_no(name)
            if no < log_min and no != prev:
                continue        # 过期日志：应用不会重放，读它只会把已删除的旧对象读回来
        log_files.append(name)
    total = len(files) + len(log_files) or 1
    step = 0
    for name in files:
        step += 1
        _prog(step / total, "read", step, total)
        p = os.path.join(dbdir, name)
        try:
            for ik, v in iter_sstable(p):
                trailer = struct.unpack("<Q", ik[-8:])[0]
                seq, typ = trailer >> 8, trailer & 0xFF
                uk = ik[:-8]
                cur = best.get(uk)
                if cur is None or seq > cur[0]:
                    best[uk] = (seq, typ, v)
        except Exception:
            continue
    for name in log_files:
        step += 1
        _prog(step / total, "read", step, total)
        p = os.path.join(dbdir, name)
        try:
            recs, _clean = _log_read(p)
            for rec in recs:
                if len(rec) < 12:
                    continue
                seq = struct.unpack("<Q", rec[:8])[0]
                cnt = struct.unpack("<I", rec[8:12])[0]
                i = 12
                for _ in range(cnt):
                    if i >= len(rec):
                        break
                    tag = rec[i]
                    i += 1
                    klen, i = _varint(rec, i)
                    key = rec[i:i + klen]
                    i += klen
                    if tag == 1:
                        vlen, i = _varint(rec, i)
                        val = rec[i:i + vlen]
                        i += vlen
                        cur = best.get(key)
                        if cur is None or seq >= cur[0]:
                            best[key] = (seq, 1, val)
                    else:
                        cur = best.get(key)
                        if cur is None or seq >= cur[0]:
                            best[key] = (seq, 0, b"")
                    seq += 1
        except Exception:
            continue
    kv = {k: v for k, (s, t, v) in best.items() if t == 1}
    if with_seq:
        return kv, (max((s for (s, _t, _v) in best.values()), default=0))
    return kv


# =============================================================================
# 5b. LevelDB journal 的读写工具
#     2.3.0 起没有“往库里追加对象”的入口了（合并功能已移除），
#     但 read_leveldb 校验日志记录用的还是这里的 CRC32C / varint / 分片逻辑。
# =============================================================================
_CRC32C_TABLE = None


def _crc32c_table():
    global _CRC32C_TABLE
    if _CRC32C_TABLE is None:
        poly = 0x82F63B78
        tbl = []
        for i in range(256):
            c = i
            for _ in range(8):
                c = (c >> 1) ^ (poly if c & 1 else 0)
            tbl.append(c)
        _CRC32C_TABLE = tbl
    return _CRC32C_TABLE


def crc32c(data):
    tbl = _crc32c_table()
    c = 0xFFFFFFFF
    for b in data:
        c = tbl[(c ^ b) & 0xFF] ^ (c >> 8)
    return c ^ 0xFFFFFFFF


def _masked_crc(data):
    c = crc32c(data)
    return (((c >> 15) | ((c << 17) & 0xFFFFFFFF)) + 0xA282EAD8) & 0xFFFFFFFF


def _put_varint(n):
    out = bytearray()
    while n >= 0x80:
        out.append((n & 0x7F) | 0x80)
        n >>= 7
    out.append(n)
    return bytes(out)


def _log_read(path):
    """读 LevelDB 日志，返回 (完整记录列表, 尾部是否干净)。

    跨块片段会自动拼接；尾部半截记录只标记为“不干净”，不抛错。
    """
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return [], False
    BS = 32768
    out, pos, buf, in_frag, clean = [], 0, bytearray(), False, True
    while pos < len(data):
        blk = data[pos:pos + BS]
        pos += BS
        i = 0
        while i + 7 <= len(blk):
            length = int.from_bytes(blk[i + 4:i + 6], "little")
            typ = blk[i + 6]
            if typ == 0 and length == 0:
                break                      # 块尾填充，跳到下一块
            end = i + 7 + length
            if end > len(blk):
                clean = False              # 半截记录
                break
            want = int.from_bytes(blk[i:i + 4], "little")
            frag = blk[i + 7:end]
            if _masked_crc(bytes([typ]) + frag) != want:
                clean = False              # 校验不过（写了一半/位翻转），后面的都不算
                break
            i = end
            if typ == 1:                   # FULL
                out.append(bytes(frag))
                buf, in_frag = bytearray(), False
            elif typ == 2:                 # FIRST
                buf, in_frag = bytearray(frag), True
            elif typ == 3:                 # MIDDLE
                if in_frag:
                    buf += frag
            elif typ == 4:                 # LAST
                if in_frag:
                    buf += frag
                    out.append(bytes(buf))
                buf, in_frag = bytearray(), False
            else:
                clean = False
                break
        if not clean:
            break
    if in_frag:
        clean = False
    return out, clean


def journal_scan(path):
    """扫一遍日志，返回 (记录数, 是否干净收尾)。"""
    recs, clean = _log_read(path)
    return len(recs), clean


def _read_slice(b, i):
    n, i = _varint(b, i)
    return b[i:i + n], i + n


def manifest_state(dbdir):
    """解析 CURRENT / MANIFEST，读出版本状态（日志号、下一个文件号、最后序号）。"""
    try:
        with open(os.path.join(dbdir, "CURRENT"), encoding="utf-8", errors="replace") as f:
            cur = f.read().strip()
    except OSError:
        return None
    path = os.path.join(dbdir, cur)
    if not os.path.isfile(path):
        return None
    recs, clean = _log_read(path)
    st = {"manifest": cur, "comparator": None, "log_number": 0,
          "prev_log_number": 0, "next_file_number": 2, "last_sequence": 0,
          "files": 0, "live_files": set(), "file_edits": 0, "clean": clean}
    for p in recs:
        i = 0
        while i < len(p):
            try:
                tag, i = _varint(p, i)
                if tag == 1:                          # comparator
                    data, i = _read_slice(p, i)
                    st["comparator"] = data.decode("ascii", "replace")
                elif tag == 2:                        # log number
                    st["log_number"], i = _varint(p, i)
                elif tag == 3:                        # next file number
                    st["next_file_number"], i = _varint(p, i)
                elif tag == 4:                        # last sequence
                    st["last_sequence"], i = _varint(p, i)
                elif tag == 9:                        # prev log number
                    st["prev_log_number"], i = _varint(p, i)
                elif tag == 5:                        # compact pointer
                    _lvl, i = _varint(p, i)
                    _k, i = _read_slice(p, i)
                elif tag == 6:                        # deleted file
                    _lvl, i = _varint(p, i)
                    num, i = _varint(p, i)
                    st["live_files"].discard(num)
                elif tag == 7:                        # new file
                    _lvl, i = _varint(p, i)
                    num, i = _varint(p, i)
                    _sz, i = _varint(p, i)
                    _a, i = _read_slice(p, i)
                    _b, i = _read_slice(p, i)
                    st["files"] += 1
                    st["file_edits"] += 1
                    st["live_files"].add(num)
                else:
                    break
            except Exception:  # noqa: BLE001
                break
    return st


def pick_log(dbdir):
    logs = [f for f in os.listdir(dbdir) if f.lower().endswith(".log")]
    if not logs:
        return None

    def num(n):
        m = re.match(r"(\d+)", n)
        return int(m.group(1)) if m else -1
    return max(logs, key=num)


class _LogAppender:
    """按 LevelDB 日志格式往文件末尾写记录（自动按 32KB 分块、分片）。"""

    def __init__(self, path):
        self.path = path
        self.f = open(path, "ab")
        self.off = os.path.getsize(path)

    def add(self, data):
        first = True
        while data:
            room = 32768 - (self.off % 32768)
            if room < 7:
                self.f.write(b"\x00" * room)
                self.off += room
                room = 32768
            take = min(len(data), room - 7)
            frag, data = data[:take], data[take:]
            if first and not data:
                typ = 1
            elif first:
                typ = 2
            elif data:
                typ = 3
            else:
                typ = 4
            hdr = struct.pack("<IHB", _masked_crc(bytes([typ]) + frag), len(frag), typ)
            self.f.write(hdr + frag)
            self.off += 7 + len(frag)
            first = False

    def close(self):
        try:
            self.f.flush()
            os.fsync(self.f.fileno())
        except OSError:
            pass
        self.f.close()


def _ve(tag, data):
    """一条 VersionEdit 字段：tag + 内容（varint 字段不再带长度前缀）。"""
    return _put_varint(tag) + data


def _file_no(name):
    m = re.match(r"(\d+)", name)
    return int(m.group(1)) if m else -1


def append_objects(dbdir, additions, log=None):
    """把 additions 写成一个**新的 .log**，并在 MANIFEST 末尾追加一条版本记录。

    不往旧日志尾巴上接，原因有三个（都实际踩过）：
      · 应用正常退出后可能根本没有 .log（数据全在 .ldb 里）；
      · 旧日志可能已被判为过期（文件号 < MANIFEST 里的日志号），接上去不会被重放；
      · 强杀进程会在日志尾巴留半截记录，接上去必坏。
    新日志号比现有所有文件都大，MANIFEST 同步更新日志号 / 下一个文件号 / 最后序号。
    """
    log = log or (lambda m: None)
    st = manifest_state(dbdir)
    if not st:
        raise RuntimeError("读不懂这个库的 MANIFEST，为安全起见不做任何追加写入")

    nums = []
    for n in os.listdir(dbdir):
        m = re.match(r"(\d+)\.(log|ldb|sst)$", n, re.I)
        if m:
            nums.append(int(m.group(1)))
        elif n.upper().startswith("MANIFEST-"):
            try:
                nums.append(int(n.split("-", 1)[1]))
            except ValueError:
                pass
    new_no = max([st["next_file_number"]] + [x + 1 for x in nums])
    logname = "%06d.log" % new_no
    while os.path.exists(os.path.join(dbdir, logname)):
        new_no += 1
        logname = "%06d.log" % new_no

    # 1) 把“应用现在还会重放”的旧日志整条搬进新日志，序号原样保留
    kept, max_seq = [], st["last_sequence"]
    for n in sorted(os.listdir(dbdir)):
        if not n.lower().endswith(".log"):
            continue
        no = _file_no(n)
        if no < st["log_number"] and no != st["prev_log_number"]:
            continue                      # 过期日志，应用本来就不会重放
        recs, _clean = _log_read(os.path.join(dbdir, n))
        for p in recs:
            if len(p) < 12:
                continue
            seq = int.from_bytes(p[0:8], "little")
            cnt = int.from_bytes(p[8:12], "little")
            if cnt and seq + cnt - 1 > max_seq:
                max_seq = seq + cnt - 1
            kept.append(p)

    # 2) 新对象按 key 升序编成若干批（LevelDB 批次里的条目本来就要按 key 有序）
    start = max_seq + 1
    seq = start
    items = sorted(additions.items()) if hasattr(additions, "items") else sorted(additions)
    batch, blen, fresh = [], 0, []
    for k, v in items:
        e = b"\x01" + _put_varint(len(k)) + k + _put_varint(len(v)) + v
        if blen and blen + len(e) > 15000:
            fresh.append(struct.pack("<QI", seq, len(batch)) + b"".join(batch))
            seq += len(batch)
            batch, blen = [], 0
        batch.append(e)
        blen += len(e)
    if batch:
        fresh.append(struct.pack("<QI", seq, len(batch)) + b"".join(batch))
        seq += len(batch)
    last_seq = max(max_seq, seq - 1)

    # 3) 写新日志
    ap = _LogAppender(os.path.join(dbdir, logname))
    try:
        for p in kept:
            ap.add(p)
        for p in fresh:
            ap.add(p)
    finally:
        ap.close()

    # 4) MANIFEST 末尾追加版本记录：日志号 → 新日志，下一个文件号 → 新号 + 1
    edit = (_ve(9, _put_varint(0))
            + _ve(2, _put_varint(new_no))
            + _ve(3, _put_varint(new_no + 1))
            + _ve(4, _put_varint(last_seq)))
    ap = _LogAppender(os.path.join(dbdir, st["manifest"]))
    try:
        ap.add(edit)
    finally:
        ap.close()

    after = manifest_state(dbdir)
    if not after or after["log_number"] != new_no:
        raise RuntimeError("MANIFEST 更新后回读不一致，请把这段信息贴到项目 issue")
    log("新建日志 %s，序号从 %d 起，MANIFEST 已更新" % (logname, start))
    return len(items), start, logname


def append_kv(dbdir, items, start_seq=None, log=None):
    """兼容旧调用（序号由库自己算）。"""
    return append_objects(dbdir, dict(items), log=log)


STORE_SKIP = ("LOCK", "CURRENT", "LOG", "LOG.OLD")


def _asset_files(dbdir):
    out = []
    for n in os.listdir(dbdir):
        low = n.lower()
        if n.upper() in STORE_SKIP:
            continue
        if low.endswith((".ldb", ".log", ".sst")) or low.startswith("manifest"):
            continue
        p = os.path.join(dbdir, n)
        if os.path.isfile(p):
            out.append(n)
    return out


# =============================================================================
# 5b. 两份存档融合（v2.6.0）
# =============================================================================
# 官方白板把“我的白板”列表存在本地库 SURFACE-159.50 的两条链表页里：
#   · 页 0x1c63b4：图库行链。锚点 0x1c63d7，链首行 0x1c63c7 指向第一行。图库里的
#     每张卡片 = 行链上的一个节点：每行 [1]=元数据键（class2）[4]=持有者 GUID
#     [5]=序号 [6]=列节点 [9]/[8]=记录对象。
#   · 页 0x1c6404：白板记录链。头节点 0x1c6905，[8]=next、[9]=prev，节点里存着
#     白板 GUID、编辑时间（.NET ticks，UTC）和记录元数据。
# 链表节点里的指针都是 (对象ID<<8)|标志位，对象 ID 是 8 字节大端。
# 融合分两种模式（v2.6.4 起自动判定）：
#
# A) 同源存档就地复活融合（_merge_kv_inplace）：两份存档来自同一台电脑 / 同一份底库
#    （所有同号 GUID 对象的前 16 字节 GUID 都一致）。同号对象大多只是同一逻辑对象的
#    不同版本（页搬迁、后续编辑、底库删卡后留下的墓碑），绝不能改号：v2.6.3 把
#    “同号不同值”对象整棵改号并改指页槽边，会破坏存储页索引槽表，导致图库正常、
#    删除白板时闪退（WhiteboardWRT+0x78bdad，索引里查不到条目、空指针解引用）。
#   1) 底库 A 原样保留；B 独有对象、缺失的边/索引原样并入（不改号）；GUID 对象同号
#      且前 16 字节 GUID 相同用 B 版本覆盖底库；同号同键的边/索引冲突保留底库版本。
#   2) 底库只剩余删卡墓碑、而 B 里仍活着的那张白板：行/列/记录骨架对象用 B 的活版本
#      就地覆盖（保留原号），行链与记录链再把它接回去。
#   3) 存储引擎桶链拼接：57 字节/0xE0 桶头（[5]=链尾、[6]=链首）在 A、B 各有一份时，
#      只保留一侧会让另一侧白板在索引里不可达——删它时应用找不到对应条目而闪退。
#      条目 65 字节/0xE4（[6]=prev、[7]=next，链尾 next 指向共享哨兵）按两条链求
#      并集：不相交时 A 链在前、B 链在后；删卡后两侧共享部分节点时公共节点不重复、
#      不成环；桶头 [6]/[5] 指向新链首/链尾，条目 prev/next 全部重写。
#   4) 行链按官方真实布局重写：锚点 0x1c63d7 的 [7]=链首；每行 [7]=prev、[8]=next；
#      尾节点是唯一的 73 字节/0x61 短节点（[8]=记录，prev 指向倒数第二行），其余为
#      81 字节/0xE1（[9]=记录）；链首行的 prev 指向尾节点成环。v2.6.3 误把 [7] 当
#      next、把“链首的下一行”当短节点，会把行链写乱（图库少卡或打开空白）。
#   5) 记录链重排（头节点 0x1c6905 的 [8]=最新、[9]=最旧；最新 73 字节/0x65，其余
#      81 字节/0xE5）、表头持有者计数（0x1c63a3 末尾 u32）与 key0 水位同步刷新。
#   6) 同一块白板（行元数据 GUID 相同）只保留一张卡，不重复接入图库。
#   7) v2.6.5：按融合后整库的实际引用重算全部 GUID 引用计数对象（GUID16 + varint(计数)
#      + kind + 8×kind 载荷），并把计数按 varint 重写（跨过 128 时对象长度 +1）。同源融合
#      后 A/B 两侧对象共同引用同一份 GUID 对象，真实引用数是两侧之和；沿用单侧旧计数会
#      让删卡时引用计数提前归零、共享对象被提前释放，剩余存活对象/索引悬挂引用已删对象
#      （.NET Native “access to the deleted pobj” 快速失败），表现为“只剩最后一张后再删
#      必闪退、删到剩一张的库重开即崩”。
#
# B) 异源改号隔离融合（_merge_kv_legacy）：两份存档同号 GUID 对象 GUID 不同（来自
#    不同电脑/不同安装的底库）。沿用 v2.6.3 的思路：B 与 A 同号不同值的对象整棵搬到
#    新号段，指针与页槽边同步改写，同键边冲突保留底库版本，行链/记录链同上重排。
#
# 实测（官方 20.11214.5532，v2.6.5）：底库 1 卡 + 另一份存档 2 卡的真机数据融合后，
# 图库同时列出全部 3 张卡，逐张开内容正确；任意顺序删到 0 张均不闪退，删卡后重开、
# 删卡后的库与原存档再次融合（复活的 3 卡）也都正常。
_MRG_CORE = frozenset((0x1c63a3, 0x1c63b4, 0x1c6404, 0x1c63c7, 0x1c63d7, 0x1c6415,
                       0x1c6905, 0x1e4fd5))
_MRG_BASE_WM = 0x1e6210
_MRG_MERGE_EDGES = True    # v2.6.3：随对象并入 B 的 26 字节边（v2.6.2 曾关闭导致卡片不显示）
_MRG_KEY0 = b"\x00" * 8
_MRG_ROW_ANCHOR = 0x1c63d7
_MRG_REC_HEAD = 0x1c6905
_MRG_HDR = 0x1c63a3
_MRG_ROW_PAGE = 0x1c63b4
_MRG_REC_PAGE = 0x1c6404


def _mrg_split(D):
    objs, edges, idx, other = {}, {}, {}, {}
    for k, v in D.items():
        if len(k) == 8 and k != _MRG_KEY0:
            objs[int.from_bytes(k, "big")] = v
        elif len(k) == 26:
            edges[k] = v
        elif len(k) == 24:
            idx[k] = v
        else:
            other[k] = v
    return objs, edges, idx, other


# ---- GUID 引用计数对象（v2.6.5）-------------------------------------------------
# 对象号末位为 2 且 >= 0x1000 的对象是应用层的 GUID 引用计数对象，存储格式为：
#     GUID(16 字节) + varint(引用计数) + kind(1 字节) + kind 个 8 字节指针载荷
# 引用计数为 varint 编码：
#   · 1~127          → 1 字节
#   · >=128          → 2 字节（低 7 位在第 1 字节并置 0x80，其余在高位字节），对象总长 +1
#   · 0x7FFFFFFF（5 字节 ff ff ff ff 07）为“常驻/不计”哨兵（这就是 len 30/54/62/78 的
#     那些 GUID 对象，它们的 [17] 不是 kind，载荷从第 22 字节开始）。
# 应用维护的不变量：计数 == 整库对象里 8 字节对齐槽位（偏移 0,8,16,… 的完整 u64，右移 8
# 位后的对象号）指向它的出现次数（不含自引用）。原生库（底库/待并入库/删卡后）实测
# 100% 满足。
_RC_SENTINEL = 0x7FFFFFFF


def _rc_varint_read(v, p=16):
    """解析 GUID 引用计数对象头；返回 (count, kind, payload_start) 或 None（不是该格式）。"""
    x = 0
    s = 0
    n = len(v)
    while p < n:
        b = v[p]
        p += 1
        x |= (b & 0x7F) << s
        if not (b & 0x80):
            break
        s += 7
        if s > 28:
            return None
    else:
        return None
    if p >= n:
        return None
    kind = v[p]
    start = p + 1
    if len(v) - start != 8 * kind:
        return None
    return x, kind, start


def _rc_varint_write(x):
    out = bytearray()
    while True:
        b = x & 0x7F
        x >>= 7
        if x:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _fix_refcounts(A, puts, log=None):
    """按融合后整库的实际引用重写 GUID 引用计数对象（就地修正 puts，v2.6.5）。

    同源融合后，一份 GUID 引用计数对象（两侧同号同 GUID，合并后只剩一份）会被 A 侧和
    B 侧的对象共同引用，真实引用数 = 两侧之和；但对象体里保存的计数是某一侧的旧值。
    不校正的话，删卡时应用按旧计数递减，共享对象会被提前归零释放，而另一侧仍有存活对象/
    索引引用它（.NET Native 抛 “access to the deleted pobj” → RaiseFailFastException），
    表现就是“删到只剩最后一张再删必闪退”。这里在写出前把计数改成真实引用数，并用 varint
    重新编码（计数跨过 128/16384 时对象长度随之增减）。
    """
    log = log or (lambda m: None)
    objs = {}
    for k, v in A.items():
        if len(k) == 8 and k != _MRG_KEY0:
            objs[int.from_bytes(k, "big")] = v
    for k, v in puts.items():
        if len(k) == 8 and k != _MRG_KEY0:
            objs[int.from_bytes(k, "big")] = v
    fixed = 0
    grown = 0
    for _ in range(6):
        cnt = Counter()
        for oid, v in objs.items():
            for o in range(0, len(v) - 7, 8):
                w = struct.unpack_from("<Q", v, o)[0]
                if not w:
                    continue
                t = w >> 8
                if t != oid:
                    cnt[t] += 1
        layer = 0
        for oid, v in list(objs.items()):
            if (oid & 0xF) != 2 or oid < 0x1000 or len(v) < 17:
                continue
            h = _rc_varint_read(v)
            if h is None:
                continue
            c, kind, start = h
            if c == _RC_SENTINEL:
                continue
            n = cnt.get(oid, 0)
            if n == c:
                continue
            nv = v[:16] + _rc_varint_write(n) + v[start - 1:]
            if len(nv) > len(v):
                grown += 1
            objs[oid] = nv
            puts[oid.to_bytes(8, "big")] = nv
            layer += 1
        fixed += layer
        if not layer:
            break
    if fixed:
        log("引用计数校正：%d 个 GUID 引用计数对象按融合后实际引用数重写（其中 %d 个计数跨过 128 对象加长）"
            % (fixed, grown))
    return fixed


def _mrg_rw(blob, mp, idsB, cls=None):
    """把 blob 里指向 B 对象的指针按 mp 改号（原地返回新 bytes）。

    类 2（GUID 对象）的指针不是 8 字节对齐的，单独按它的记录格式解析：
    GUID16 + tag + N×u64 LE 指针（tag 以 0xffffffff 结尾时多 2 字节）。
    """
    if cls == 2 and len(blob) >= 18:
        h = _rc_varint_read(blob)
        if h is not None:
            _, cnt, start = h[0], h[1], h[2]
            b = None
            for j in range(cnt):
                o = start + 8 * j
                w = struct.unpack_from("<Q", blob, o)[0]
                if w and w in idsB and mp[w] != w:
                    if b is None:
                        b = bytearray(blob)
                    struct.pack_into("<Q", b, o, mp[w])
            return blob if b is None else bytes(b)
    b = None
    for o in range(0, len(blob) - 7, 8):
        w = struct.unpack_from("<Q", blob, o)[0]
        if not w:
            continue
        if w in idsB:
            nw = mp[w]
        else:
            sh = w >> 8
            if sh and sh in idsB:
                nw = (mp[sh] << 8) | (w & 0xFF)
            else:
                continue
        if nw != w:
            if b is None:
                b = bytearray(blob)
            struct.pack_into("<Q", b, o, nw)
    return blob if b is None else bytes(b)


def _mrg_q(v, idx):
    return struct.unpack_from("<Q", v, idx * 8)[0]


def _mrg_gen(objs):
    """判断本地库的白板列表布局代：“modern”（当前 20.11214.x 在用的布局，记录页头节点
    0x1c6905 是 81 字节/0xE5 哨兵）还是“legacy”（较早版本留下的布局：0x1c6905 本身就是
    一个 73 字节/0x65 的记录节点，行/记录的组织与索引方式不同）。两代的对象图不能直接混合。"""
    v = objs.get(0x1c6905)
    if v is None:
        return "unknown"
    return "legacy" if len(v) == 73 else "modern"


def _merge_kv_legacy(A, B, log=None):
    """旧版改号隔离融合（用于两份对象编号体系不同的存档，例如来自不同电脑/不同安装的底库）。"""
    log = log or (lambda m: None)
    objsA, edgesA, idxA, othA = _mrg_split(A)
    objsB, edgesB, idxB, othB = _mrg_split(B)
    if not objsA or not objsB:
        raise RuntimeError("本地库为空或无法解析，不能融合")
    for tag, objs in (("底库", objsA), ("待并入库", objsB)):
        if _MRG_ROW_ANCHOR not in objs or _MRG_REC_HEAD not in objs:
            raise RuntimeError("%s不是这份白板版本（20.11214.x）的本地库：缺少白板列表页对象" % tag)
    gen_a = _mrg_gen(objsA)
    gen_b = _mrg_gen(objsB)
    if gen_a != gen_b:
        legacy = "底库存档" if gen_a == "legacy" else "待并入库"
        raise RuntimeError(
            "两份存档的存储布局不同：%s 是较早版本的白板数据（旧版列表布局），另一份是当前版本（20.11214.x）的数据，"
            "不能直接融合。请先用已安装的 Microsoft Whiteboard 打开较早版本的那份库并新建或编辑一块白板（应用会自动"
            "升级为当前布局），保存后再融合；若两份存档原本来自不同电脑或不同次安装的底库，升级后仍可能因底库来源不同而无法融合。"
            % legacy)
    idsB = set(objsB)
    wmA = struct.unpack_from("<Q", A[_MRG_KEY0], 0)[0]
    wmB = struct.unpack_from("<Q", B[_MRG_KEY0], 0)[0]
    maxA = max(objsA)
    maxB = max(objsB)
    cur = (max(wmA, wmB, maxA + 0x10, maxB + 0x10) + 0xF) & ~0xF
    def _raw_rows(objs):
        av = objs.get(_MRG_ROW_ANCHOR)
        out = []
        if av is None or (av[0] & 0xFF) == 0x45:
            return out
        h = _mrg_q(av, 7) >> 8
        while h and (h & 0xF) == 7 and h not in out and len(out) < 4096:
            out.append(h)
            v = objs.get(h)
            if v is None:
                break
            nx = _mrg_q(v, 7) >> 8
            if (nx & 0xF) != 7:
                break
            h = nx
        return out
    def _raw_recs(objs):
        out = []
        v = objs.get(_MRG_REC_HEAD)
        if v is None:
            return out
        h = _mrg_q(v, 8) >> 8
        while h and h != _MRG_REC_HEAD and h not in out and len(out) < 65536:
            out.append(h)
            v = objs.get(h)
            if v is None:
                break
            h = _mrg_q(v, 8) >> 8
        return out
    def _obj_refs(i, v):
        out = set()
        if (i & 0xF) == 2 and len(v) >= 18:
            h = _rc_varint_read(v)
            if h is not None:
                offs = range(h[2], h[2] + 8 * h[1], 8)
            else:
                offs = range(0, len(v) - 7, 8)
        else:
            offs = range(0, len(v) - 7, 8)
        for o in offs:
            w = struct.unpack_from("<Q", v, o)[0]
            if not w:
                continue
            if w in idsB:
                out.add(w)
            elif (w & 0xFF) == 0 and (w >> 8) in idsB:
                out.add(w >> 8)
        return out
    _seeds = set(_raw_rows(objsB)) | set(_raw_recs(objsB))
    _force_ids = set()
    _vis = set()
    _front = set(_seeds)
    while _front:
        i = _front.pop()
        if i in _vis:
            continue
        _vis.add(i)
        if i in _MRG_CORE:
            continue
        v = objsB.get(i)
        if v is None:
            continue
        if i < _MRG_BASE_WM and i in objsA and objsA[i] != v:
            _force_ids.add(i)
        if i in objsA and objsA[i] == v:
            continue
        for t in _obj_refs(i, v):
            if t not in _vis:
                _front.add(t)
    log("图库卡片依赖图 %d 个非共享对象，其中低号冲突需隔离 %d 个：%s"
        % (len(_vis), len(_force_ids), " ".join("%x" % x for x in sorted(_force_ids))))
    mp = {i: i for i in idsB}
    # v2.6.3：被强制改号的 GUID 对象若与底库同号对象是同一个 GUID（同一 GUID 的旧/新版本），
    # 不再改到新号段（那样会让同一 GUID 出现两个对象），而是保留原号、用待并入库里的版本覆盖底库旧值。
    _over = set()
    for _i, _v in objsB.items():
        if (_i & 0xF) != 2 or len(_v) < 18:
            continue
        _av = objsA.get(_i)
        if _av is None or len(_av) < 18 or _v[:16] != _av[:16]:
            continue
        _over.add(_i)
        _force_ids.discard(_i)
    if _over:
        log("GUID 对象同号新旧版本，保留原号并用待并入库版本覆盖底库旧值：%s"
            % " ".join("%x" % i for i in sorted(_over)))
    # v2.6.3：18 字节 GUID 对象（16B GUID + 2B 尾部）按 16 字节 GUID 值对齐底库已有对象，
    # 不再为撞号（仅尾部引用计数不同）的同一 GUID 复制一份新对象，避免同一 GUID 出现两个对象 ID。
    _guidA = {}
    for _i, _v in objsA.items():
        if len(_v) == 18:
            _guidA.setdefault(_v[:16], _i)
    _alias = set()
    _alias_over = set()
    for _i, _v in objsB.items():
        if _i in _over:
            continue
        if len(_v) == 18 and _v[:16] in _guidA:
            _a = _guidA[_v[:16]]
            mp[_i] = _a
            _alias.add(_i)
            if objsA.get(_a) != _v:
                _alias_over.add(_i)
    log("GUID 对齐：%d 个待并入库 GUID 对象复用底库同值对象：%s" % (len(_alias), " ".join("%x->%x" % (i, mp[i]) for i in sorted(_alias))))
    fresh = {}
    passes = 0
    changed = True
    while changed:
        changed = False
        passes += 1
        for i in sorted(idsB):
            if i in fresh or i in _alias or i in _over or i in _MRG_CORE or (i < _MRG_BASE_WM and i not in _force_ids):
                continue
            av = objsA.get(i)
            if av is None:
                continue
            if _mrg_rw(objsB[i], mp, idsB, i & 0xF) != av:
                mp[i] = cur | (i & 0xF)
                fresh[i] = mp[i]
                cur += 0x10
                changed = True
    log("待并入库 %d 个对象，其中 %d 个同号不同值已改到新号段（迭代 %d 轮）"
        % (len(idsB), len(fresh), passes))

    puts = {}
    for i, v in objsB.items():
        ni = mp[i]
        if i in _over:
            puts[i.to_bytes(8, "big")] = _mrg_rw(v, mp, idsB, i & 0xF)
            continue
        if i in _alias:
            if i in _alias_over:
                puts[mp[i].to_bytes(8, "big")] = _mrg_rw(v, mp, idsB, i & 0xF)
            continue
        nv = _mrg_rw(v, mp, idsB, i & 0xF)
        if ni == i:
            if i in objsA:
                if objsA[i] == nv or i in _MRG_CORE or (i < _MRG_BASE_WM and i not in _force_ids):
                    continue
                raise RuntimeError("内部错误：对象 %x 的撞号未解决" % i)
            puts[i.to_bytes(8, "big")] = nv
            continue
        puts[ni.to_bytes(8, "big")] = nv
    # 26 字节边：<parent 8B><child 8B><tag 2B><payload 8B>，值=8B LE 节点 ID
    edge_conf = 0
    edges_skipped = 0
    for k, v in edgesB.items():
        p = int.from_bytes(k[:8], "big")
        c = int.from_bytes(k[8:16], "big")
        nk = mp.get(p, p).to_bytes(8, "big") + mp.get(c, c).to_bytes(8, "big") + k[16:]
        if len(v) == 8:
            t = int.from_bytes(v, "little")
            nv = mp.get(t, t).to_bytes(8, "little")
        else:
            nv = _mrg_rw(v, mp, idsB)
        if nk in edgesA:
            if edgesA[nk] != nv:
                edge_conf += 1
            continue
        edges_skipped += 1
        if _MRG_MERGE_EDGES:
            puts[nk] = nv
    # 24 字节三元组索引
    _idx_a_fix = 0
    for k, v in idxB.items():
        parts = [int.from_bytes(k[o:o + 8], "big") for o in (0, 8, 16)]
        _a0 = parts[0]
        if _a0 > 0x1000 and _a0 not in idsB:
            for _d in (10, 11, 12):
                if (_a0 - _d) in idsB:
                    _t = _a0 - _d
                    if mp.get(_t, _t) != _t:
                        parts[0] = mp[_t] + _d
                        _idx_a_fix += 1
                    break
        nk = b"".join(mp.get(x, x).to_bytes(8, "big") for x in parts)
        if len(v) == 8:
            t = int.from_bytes(v, "little")
            nv = mp.get(t, t).to_bytes(8, "little")
        else:
            nv = _mrg_rw(v, mp, idsB)
        if nk in idxA:
            av = idxA[nk]
            if av == nv:
                continue
            if not av and nv:
                puts[nk] = nv
            continue
        puts[nk] = nv
    log("索引 a 字段随改号重写 %d 条" % _idx_a_fix)
    # 其余键（跳过底库水位）
    for k, v in othB.items():
        if k == _MRG_KEY0:
            continue
        puts[k] = _mrg_rw(v, mp, idsB) if isinstance(v, (bytes, bytearray)) else v

    def M(i):
        k = i.to_bytes(8, "big")
        return puts.get(k, objsA.get(i))

    def setM(i, v):
        puts[i.to_bytes(8, "big")] = v

    # ---------- 读原库的两条链 ----------
    def rows(get):
        av = get(_MRG_ROW_ANCHOR)
        out = []
        if av is None or (av[0] & 0xFF) == 0x45:
            return out                      # 空行链（应用还没迁移过的底库）
        h = _mrg_q(av, 7) >> 8
        while h and (h & 0xF) == 7 and h not in out and len(out) < 4096:
            out.append(h)
            v = get(h)
            if v is None:
                break
            nx = _mrg_q(v, 7) >> 8
            if (nx & 0xF) != 7:
                break
            h = nx
        return out

    def recs(get):
        out = []
        v = get(_MRG_REC_HEAD)
        if v is None:
            return out
        h = _mrg_q(v, 8) >> 8
        while h and h != _MRG_REC_HEAD and h not in out and len(out) < 65536:
            out.append(h)
            v = get(h)
            if v is None:
                break
            h = _mrg_q(v, 8) >> 8
        return out

    listA7 = rows(lambda i: objsA.get(i))
    listB7 = rows(lambda i: objsB.get(i))
    seqA5 = recs(lambda i: objsA.get(i))
    seqB5 = recs(lambda i: objsB.get(i))
    listB7m = [mp[x] for x in listB7]
    seqB5m = [mp[x] for x in seqB5]
    log("底库行链 %s；待并入库行链 %s → %s"
        % (" → ".join("%x" % x for x in listA7) or "(空)",
           " → ".join("%x" % x for x in listB7) or "(空)",
           " → ".join("%x" % x for x in listB7m) or "(空)"))

    # ---------- 行链拼接 ----------
    setA7 = set(listA7)
    skipped_base_row = None
    # v2.6.2：待并入库的链首行不再无条件丢弃。只有当它和底库行链里的某个行节点是同一个对象
    # （同一张白板卡在两边被先后保存过，只是时间戳等字段不同而被改号）时才视为重复卡，保留
    # 底库版本；底库重建/重排后链首行常常是待并入库里真实的一张新卡（对象与底库撞号已改到新号），
    # 这时必须接入图库，否则会少一张卡（v2.6.1 的“链首行=底板副本”假设会误删真实卡片）。
    dropB7 = set()
    if listA7 and listB7:
        _bid = listB7[0]
        if _bid in setA7:
            skipped_base_row = mp[_bid]
            dropB7.add(mp[_bid])

    # v2.6.3：按白板 GUID 去重。同一块白板在底库与待并入库各有一张卡（同一 GUID 的
    # 两个修订版本）时，保留底库版本，不把待并入库的旧版本再接成第二张卡（否则图库里同
    # 一 GUID 出现两行、两个 GUID 对象，删除任一卡时应用闪退）。
    def _row_gid_key(objs, rid):
        v = objs.get(rid)
        if v is None or len(v) not in (73, 81):
            return None
        g = _mrg_q(v, 4) >> 8
        gv = objs.get(g)
        return gv[:16] if (gv is not None and len(gv) >= 16) else g
    _a_guids = {}
    _a_keep = []
    _a_drop = set()
    for _r in listA7:
        _k = _row_gid_key(objsA, _r)
        if _k is not None and _k in _a_guids:
            _a_drop.add(_r)
            log("底库卡片 %x 与 %x 的 GUID 相同（旧版融合遗留的重复卡），保留前者、不接入后者的重复卡"
                % (_r, _a_guids[_k]))
        else:
            if _k is not None:
                _a_guids[_k] = _r
            _a_keep.append(_r)
    listA7 = _a_keep
    _dup_guids = set()
    for _r in listB7:
        _k = _row_gid_key(objsB, _r)
        if _k in _a_guids:
            dropB7.add(mp[_r])
            _dup_guids.add(_k)
            log("待并入库卡片 %x 与底库卡片 %x 是同一块白板（GUID 相同），保留底库版本、不重复接入图库"
                % (_r, _a_guids[_k]))
    newB7 = [x for x in listB7m if x not in setA7 and x not in dropB7]
    if skipped_base_row is not None:
        log("待并入库的链首行 %x 与底库行节点同源（同一张卡片的旧版本），保留底库版本、不重复接入图库" % listB7[0])
    if listA7:
        merged7 = [listA7[0]] + newB7 + listA7[1:]
    elif newB7:
        merged7 = listB7m                   # 底库还没行链：直接沿用 B 的行序
    else:
        merged7 = []
    log("融合后行链 %s（%d 张卡片）"
        % (" → ".join("%x" % x for x in merged7) or "(空)", len(merged7)))

    if merged7:
        n = len(merged7)
        av0 = M(_MRG_ROW_ANCHOR)
        if len(av0) == 81:
            tail = av0[80:81]
        elif len(av0) == 73:
            tail = av0[72:73]
        else:
            raise RuntimeError("行链锚点对象长度异常：%d" % len(av0))
        av = bytearray(av0[:64]) + b"\x00" * 16
        own = _mrg_q(av0, 0) >> 8
        struct.pack_into("<Q", av, 0, (own << 8) | 0x65)
        struct.pack_into("<Q", av, 7 * 8, (merged7[0] << 8) | (_mrg_q(av0, 7) & 0xFF))
        struct.pack_into("<Q", av, 8 * 8, (_MRG_ROW_ANCHOR << 8) | (_mrg_q(av0, 8) & 0xFF))
        struct.pack_into("<Q", av, 9 * 8, 0)
        setM(_MRG_ROW_ANCHOR, bytes(av) + tail)
        for idx, rid in enumerate(merged7):
            v = M(rid)
            if v is None:
                raise RuntimeError("行链节点 %x 不存在" % rid)
            nxt = merged7[(idx + 1) % n]
            prv = merged7[idx - 1]
            # 原生布局：链首行之后第一个节点是唯一的 73B/0x61 短节点（[8]=记录），
            # 其余都是 81B/0xE1（[8]=prev、[9]=记录）。图库按 next 顺序列出卡片。
            short_node = (idx == 1)
            if (len(v) not in (73, 81) or (_mrg_q(v, 0) >> 8) != _MRG_ROW_PAGE
                    or (v[0] & 0xFF) not in (0xE1, 0x61)):
                raise RuntimeError(
                    "两份存档的底库来源不同：对象 %x 在底库存档里不是白板列表的行节点（%d 字节/0x%02x/所属 0x%x），"
                    "两边对象编号体系不一致，不能直接融合。请确认两份存档来自同一台电脑或同一份底库。"
                    % (rid, len(v), v[0] if v else 0, _mrg_q(v, 0) >> 8 if len(v) >= 8 else 0))
            if len(v) == 81:
                rec = _mrg_q(v, 9) >> 8
                tail = v[80:81]
            else:
                rec = _mrg_q(v, 8) >> 8
                tail = v[72:73]
            base = bytearray(v[:64])
            own = _mrg_q(v, 0) >> 8
            struct.pack_into("<Q", base, 0, (own << 8) | (0x61 if short_node else 0xE1))
            struct.pack_into("<Q", base, 7 * 8, (nxt << 8) | (_mrg_q(v, 7) & 0xFF))
            if short_node:
                nv = bytes(base) + struct.pack("<Q", (rec << 8) | 0) + tail
                if len(nv) != 73:
                    raise RuntimeError("行节点 %x 重写后长度异常：%d" % (rid, len(nv)))
            else:
                nv = (bytes(base) + struct.pack("<Q", (prv << 8) | 0)
                      + struct.pack("<Q", (rec << 8) | 0) + tail)
                if len(nv) != 81:
                    raise RuntimeError("行节点 %x 重写后长度异常：%d" % (rid, len(nv)))
            setM(rid, nv)

    # ---------- 记录链 ----------
    setA5 = set(seqA5)
    _rec_keepA = set()
    for _r in listA7:
        _v = objsA.get(_r)
        if _v is None:
            continue
        _rec_keepA.add((_mrg_q(_v, 9) >> 8) if len(_v) == 81 else (_mrg_q(_v, 8) >> 8))
    _rec_dropA = set()
    for _r in _a_drop:
        _v = objsA.get(_r)
        if _v is None:
            continue
        _rp = (_mrg_q(_v, 9) >> 8) if len(_v) == 81 else (_mrg_q(_v, 8) >> 8)
        if _rp in setA5 and _rp not in _rec_keepA:
            _rec_dropA.add(_rp)
    if _rec_dropA:
        log("底库重复卡对应的记录节点不接入记录链：%s" % " ".join("%x" % x for x in sorted(_rec_dropA)))
        seqA5 = [x for x in seqA5 if x not in _rec_dropA]
    newB5 = []
    for x in seqB5m:
        if x in setA5:
            continue
        _orid = None
        for _b, _m in zip(seqB5, seqB5m):
            if _m == x:
                _orid = _b
                break
        if _orid is not None and _dup_guids:
            _bv = objsB.get(_orid)
            if _bv is not None and len(_bv) in (73, 81):
                _g = _mrg_q(_bv, 4) >> 8
                _gv = objsB.get(_g)
                _gk = _gv[:16] if (_gv is not None and len(_gv) >= 16) else _g
                if _gk in _dup_guids:
                    log("待并入库记录 %x 属于被去重的同一块白板，不并入记录链" % _orid)
                    continue
        newB5.append(x)
    merged5 = (newB5 + list(seqA5)) if (seqA5 or newB5) else []
    log("融合后记录链 %s" % (" → ".join("%x" % x for x in merged5) or "(空)"))
    if merged5:
        m = len(merged5)
        for idx, rid in enumerate(merged5):
            v = M(rid)
            if v is None:
                raise RuntimeError("记录节点 %x 不存在" % rid)
            nxt = merged5[idx + 1] if idx + 1 < m else _MRG_REC_HEAD
            prv = merged5[idx - 1] if idx > 0 else _MRG_REC_HEAD
            newest = (idx == 0)
            if (len(v) not in (73, 81) or (_mrg_q(v, 0) >> 8) != _MRG_REC_PAGE
                    or (v[0] & 0xFF) not in (0xE5, 0x65)):
                raise RuntimeError(
                    "两份存档的底库来源不同：对象 %x 在底库存档里不是白板记录链的节点（%d 字节/0x%02x/所属 0x%x），"
                    "两边对象编号体系不一致，不能直接融合。请确认两份存档来自同一台电脑或同一份底库。"
                    % (rid, len(v), v[0] if v else 0, _mrg_q(v, 0) >> 8 if len(v) >= 8 else 0))
            if len(v) == 81:
                tail = v[80:81]
            else:
                tail = v[72:73]
            base = bytearray(v[:72])
            own = _mrg_q(v, 0) >> 8
            struct.pack_into("<Q", base, 0, (own << 8) | (0x65 if newest else 0xE5))
            struct.pack_into("<Q", base, 8 * 8, (nxt << 8) | (_mrg_q(v, 8) & 0xFF))
            if newest:
                nv = bytes(base) + tail
                if len(nv) != 73:
                    raise RuntimeError("记录节点 %x 重写后长度异常：%d" % (rid, len(nv)))
            else:
                nv = bytes(base) + struct.pack("<Q", (prv << 8) | 0) + tail
                if len(nv) != 81:
                    raise RuntimeError("记录节点 %x 重写后长度异常：%d" % (rid, len(nv)))
            setM(rid, nv)
        vh = bytearray(M(_MRG_REC_HEAD))
        if len(vh) == 73:
            vh = bytearray(vh[:72] + struct.pack("<Q", 0) + b"\x00")
        struct.pack_into("<Q", vh, 8 * 8, (merged5[0] << 8) | (_mrg_q(vh, 8) & 0xFF))
        struct.pack_into("<Q", vh, 9 * 8, (merged5[-1] << 8) | (_mrg_q(vh, 9) & 0xFF))
        vh[0] = (vh[0] & ~0xFF) | 0xE5
        setM(_MRG_REC_HEAD, bytes(vh))

    # ---------- 表头持有者计数 ----------
    holders = set()
    for src in (edgesA, puts):
        for k in src:
            if len(k) == 26 and int.from_bytes(k[:8], "big") == _MRG_REC_PAGE and k[16:18] == b"\x80\x00":
                holders.add(int.from_bytes(k[8:16], "big"))
    hv = bytearray(M(_MRG_HDR))
    struct.pack_into("<I", hv, len(hv) - 4, len(holders))
    setM(_MRG_HDR, bytes(hv))

    puts[_MRG_KEY0] = struct.pack("<QQ", cur, 0xFFFFFFFFFFFFFFF0)
    info = {
        "remapped": len(fresh), "mp": mp, "rows": merged7, "records": merged5,
        "skipped_row": skipped_base_row, "holders": len(holders),
        "edge_conflicts": edge_conf, "edges_skipped": edges_skipped,
    }
    return puts, info


def _merge_kv_inplace(A, B, log=None):
    """同源存档就地复活融合（v2.6.4）。

    同一台电脑/同一份底库的两份存档（例如最新库 A 与较早备份 B）里，同号对象绝大多数是
    同一逻辑对象的不同版本：页搬迁、后续编辑、或者底库删除白板后留下的墓碑。v2.6.3 把
    “同号不同值”的对象整棵改号复制并把页槽边改指新号，会破坏存储页索引槽表，导致图库
    正常但删除白板闪退（WhiteboardWRT+0x78bdad）；也不该把 B 的旧页索引/日志指针直接
    覆盖 A（会让 A 侧卡片删卡时崩溃）。正确做法：
      1) 底库 A 原样保留；B 独有对象、缺失的边/索引原样并入（不改号）。
      2) GUID 对象同号同 GUID：用 B 的新/旧版本覆盖底库（复活被删白板的元数据、页描述）。
      3) B 侧将被接入图库、而底库只剩余删卡墓碑的白板：把它的行/列/记录对象用 B 的活版本
         就地覆盖（保留原号）。
      4) 存储引擎里两侧“桶→条目”链头指针不同的共享容器（57B/0xE0，[5]=链尾、[6]=链首，
         条目 65B/0xE4 用 [6]=prev、[7]=next 串联到共享哨兵）：把 A 链与 B 链首尾拼成一
         条完整链，让两侧白板在索引里都可达；只保留一侧会导致删除另一侧白板时闪退。
      5) 行链按官方真实布局重写（锚点[7]=链首；节点[7]=prev、[8]=next；尾节点是唯一的
         73B/0x61 短节点，[8]=记录）；记录链重排（[8]=更旧、[9]=更新；最新 73B/0x65，
         其余 81B/0xE5），刷新表头持有者计数与 key0 水位。
    """
    log = log or (lambda m: None)
    objsA, edgesA, idxA, othA = _mrg_split(A)
    objsB, edgesB, idxB, othB = _mrg_split(B)
    idsB = set(objsB)
    wmA = struct.unpack_from("<Q", A[_MRG_KEY0], 0)[0]
    wmB = struct.unpack_from("<Q", B[_MRG_KEY0], 0)[0]
    maxA = max(objsA)
    maxB = max(objsB)
    cur = (max(wmA, wmB, maxA + 0x10, maxB + 0x10) + 0xF) & ~0xF

    def _raw_rows(objs):
        """按官方布局从锚点 [7]=链首沿 [8]=next 走；尾节点（73B 短节点）[8] 是记录，停止。"""
        av = objs.get(_MRG_ROW_ANCHOR)
        out = []
        if av is None or (av[0] & 0xFF) == 0x45:
            return out
        h = _mrg_q(av, 7) >> 8
        while h and (h & 0xF) == 7 and h not in out and len(out) < 4096:
            out.append(h)
            v = objs.get(h)
            if v is None or len(v) not in (73, 81):
                break
            if len(v) == 73:
                break
            nx = _mrg_q(v, 8) >> 8
            if (nx & 0xF) != 7:
                break
            h = nx
        return out

    def _raw_recs(objs):
        out = []
        v = objs.get(_MRG_REC_HEAD)
        if v is None:
            return out
        h = _mrg_q(v, 8) >> 8
        while h and h != _MRG_REC_HEAD and h not in out and len(out) < 65536:
            out.append(h)
            v = objs.get(h)
            if v is None:
                break
            h = _mrg_q(v, 8) >> 8
        return out

    def _obj_refs(i, v):
        out = set()
        if (i & 0xF) == 2 and len(v) >= 18:
            h = _rc_varint_read(v)
            if h is not None:
                offs = range(h[2], h[2] + 8 * h[1], 8)
            else:
                offs = range(0, len(v) - 7, 8)
        else:
            offs = range(0, len(v) - 7, 8)
        for o in offs:
            w = struct.unpack_from("<Q", v, o)[0]
            if not w:
                continue
            if w in idsB:
                out.add(w)
            elif (w & 0xFF) == 0 and (w >> 8) in idsB:
                out.add(w >> 8)
        return out

    def _board_guid(objs, rid):
        v = objs.get(rid)
        if v is None or len(v) not in (73, 81):
            return None
        mv = objs.get(_mrg_q(v, 1) >> 8)
        if mv is not None and len(mv) >= 18:
            return mv[:16]
        bv = objs.get(_mrg_q(v, 4) >> 8)
        if bv is not None and len(bv) >= 18:
            return bv[:16]
        return None

    listA7 = _raw_rows(objsA)
    listB7 = _raw_rows(objsB)
    seqA5 = _raw_recs(objsA)
    seqB5 = _raw_recs(objsB)

    puts = {}

    # 1) GUID 对象：同号同 GUID 用 B 版本覆盖底库；同 GUID 不同号（底部没有同号对象）才对齐
    _over = 0
    for i, vb in objsB.items():
        if (i & 0xF) != 2 or len(vb) < 18:
            continue
        va = objsA.get(i)
        if va is not None and (i & 0xF) == 2 and len(va) >= 18 and va[:16] == vb[:16]:
            if va != vb:
                puts[i.to_bytes(8, "big")] = vb
                _over += 1
    log("同源就地融合：GUID 对象同号同值用待并入库版本覆盖 %d 个" % _over)

    # 2) B 独有对象原样并入
    _b_only = 0
    for i, vb in objsB.items():
        if i not in objsA:
            puts[i.to_bytes(8, "big")] = vb
            _b_only += 1
    log("待并入库独有对象原地导入 %d 个（不改号）" % _b_only)

    # 3) 待复活白板的行/列/记录：底库同号对象若只是删卡墓碑/旧版本，用 B 的活版本就地覆盖
    _a_live_guids = set()
    for r in listA7:
        g = _board_guid(objsA, r)
        if g is not None:
            _a_live_guids.add(g)
    _resurrect = set()
    for r in listB7:
        if r in objsA and r in set(listA7):
            continue
        g = _board_guid(objsB, r)
        if g is not None and g in _a_live_guids:
            # 底库图库里已有同一块白板的活卡片：保留底库版本，不复活旧副本
            continue
        vr = objsB.get(r)
        if vr is None:
            continue
        if r in objsA and g is not None and _board_guid(objsA, r) != g:
            continue                      # 同号不同白板（不同实体），不覆盖底库
        col = _mrg_q(vr, 6) >> 8
        rec = (_mrg_q(vr, 9) >> 8) if len(vr) == 81 else (_mrg_q(vr, 8) >> 8)
        for oid in (r, col, rec):
            if oid in objsB and oid in objsA and oid not in _MRG_CORE:
                if put_needed(objsA[oid], objsB[oid]):
                    _resurrect.add(oid)
    for oid in sorted(_resurrect):
        puts[oid.to_bytes(8, "big")] = objsB[oid]
    if _resurrect:
        log("复活白板骨架对象就地覆盖底库旧版本：%s" % " ".join("%x" % x for x in sorted(_resurrect)))

    # 4) 边：底库边全部保留；仅并入底库没有的边（同键冲突以底库为准）
    edge_conf = 0
    edge_added = 0
    for k, v in edgesB.items():
        if k in edgesA:
            if edgesA[k] != v:
                edge_conf += 1
            continue
        puts[k] = v
        edge_added += 1
    log("并入待并入库独有边 %d 条（同键冲突 %d 条保留底库版本）" % (edge_added, edge_conf))

    # 5) 24 字节三元组索引：底库索引全部保留；并入底库没有的
    idx_conf = 0
    idx_added = 0
    for k, v in idxB.items():
        if k in idxA:
            if idxA[k] != v:
                idx_conf += 1
            continue
        puts[k] = v
        idx_added += 1
    log("并入待并入库独有索引 %d 条（同键冲突 %d 条保留底库版本）" % (idx_added, idx_conf))

    # 6) 其余键（跳过水位）
    for k, v in othB.items():
        if k == _MRG_KEY0:
            continue
        if k not in A:
            puts[k] = v

    # 7) 存储引擎桶链拼接：57B/0xE0 桶头（[5]=链尾、[6]=链首），条目 65B/0xE4 用 [6]=prev、[7]=next
    def _q(v, j):
        return _mrg_q(v, j) if (j + 1) * 8 <= len(v) else 0

    def _chain_list(objs, head):
        """沿条目 [7]=next 走完整桶链，返回 (节点列表, 链尾 next 哨兵)；结构异常返回 (None, None)。"""
        out = []
        seen = set()
        cur_id = head
        while cur_id and cur_id not in seen and len(out) < 4096:
            v = objs.get(cur_id)
            if v is None or len(v) != 65 or (v[0] & 0xFF) != 0xE4:
                return None, None
            seen.add(cur_id)
            out.append(cur_id)
            nxt = _q(v, 7) >> 8
            nv = objs.get(nxt)
            if nv is not None and len(nv) == 65 and (nv[0] & 0xFF) == 0xE4 and (_q(nv, 6) >> 8) == cur_id:
                cur_id = nxt
                continue
            return out, nxt
        return None, None

    _spliced = 0
    for h, va in objsA.items():
        vb = objsB.get(h)
        if vb is None or va == vb:
            continue
        if len(va) != 57 or (va[0] & 0xFF) != 0xE0 or len(vb) != 57 or (vb[0] & 0xFF) != 0xE0:
            continue
        a_head = _q(va, 6) >> 8
        a_tail = _q(va, 5) >> 8
        b_head = _q(vb, 6) >> 8
        b_tail = _q(vb, 5) >> 8
        if not (a_head and b_head and a_tail and b_tail):
            continue
        ea = objsA.get(a_head)
        eb = objsB.get(b_head)
        if ea is None or eb is None:
            continue
        if not (len(ea) == 65 and (ea[0] & 0xFF) == 0xE4 and len(eb) == 65 and (eb[0] & 0xFF) == 0xE4):
            continue
        if (_q(ea, 6) >> 8) != h or (_q(eb, 6) >> 8) != h:
            continue
        la, a_sent = _chain_list(objsA, a_head)
        lb, b_sent = _chain_list(objsB, b_head)
        if not la or not lb or a_sent is None or a_sent != b_sent:
            continue
        if la[-1] != a_tail or lb[-1] != b_tail:
            continue                       # 桶头 [5] 与链尾不一致：结构异常，不冒险改
        if la == lb:
            continue
        # 求并集链：不相交时 A 链在前、B 链在后；有公共节点（删卡后两侧链共享尾部节点）时
        # 把 B 独有节点按 B 的顺序插到其前驱（A 中已有节点）之后，公共节点不重复、不成环。
        sa = set(la)
        sb = set(lb)
        if not (sa & sb):
            new_chain = list(la) + list(lb)
        else:
            res = list(la)
            for i, x in enumerate(lb):
                if x in sa:
                    continue
                anchor = None
                for j in range(i - 1, -1, -1):
                    if lb[j] in sa:
                        anchor = lb[j]
                        break
                if anchor is None:
                    pos = 0
                    while pos < len(res) and res[pos] in sb:
                        pos += 1
                    res.insert(pos, x)
                else:
                    res.insert(res.index(anchor) + 1, x)
            new_chain = res
        # 重写整条链：桶头 [6]=链首、[5]=链尾；条目 [6]=prev（链首→桶头）、[7]=next（链尾→哨兵）
        vh = bytearray(va)
        struct.pack_into("<Q", vh, 6 * 8, (new_chain[0] << 8) | (vh[6 * 8] & 0xFF))
        struct.pack_into("<Q", vh, 5 * 8, (new_chain[-1] << 8) | (vh[5 * 8] & 0xFF))
        puts[h.to_bytes(8, "big")] = bytes(vh)
        for idx, nid in enumerate(new_chain):
            src = objsA.get(nid)
            if src is None:
                src = objsB.get(nid)
            if src is None or len(src) != 65 or (src[0] & 0xFF) != 0xE4:
                raise RuntimeError("桶链 %x 的条目 %x 结构异常" % (h, nid))
            prev_id = h if idx == 0 else new_chain[idx - 1]
            next_id = new_chain[idx + 1] if idx + 1 < len(new_chain) else a_sent
            vn = bytearray(src)
            struct.pack_into("<Q", vn, 6 * 8, (prev_id << 8) | (vn[6 * 8] & 0xFF))
            struct.pack_into("<Q", vn, 7 * 8, (next_id << 8) | (vn[7 * 8] & 0xFF))
            puts[nid.to_bytes(8, "big")] = bytes(vn)
        _spliced += 1
        log("桶链拼接：%x 链 [%s] + [%s] → [%s]"
            % (h, "…".join("%x" % x for x in la), "…".join("%x" % x for x in lb),
               "…".join("%x" % x for x in new_chain)))
    if _spliced == 0:
        log("未发现需要拼接的共享桶链")

    def M(i):
        k = i.to_bytes(8, "big")
        return puts.get(k, objsA.get(i))

    def setM(i, v):
        puts[i.to_bytes(8, "big")] = v

    # 8) 行链拼接与重写（按官方真实布局）
    setA7 = set(listA7)
    skipped_base_row = None

    def _row_gid_key(objs, rid):
        v = objs.get(rid)
        if v is None or len(v) not in (73, 81):
            return None
        kv = objs.get(_mrg_q(v, 1) >> 8)
        if kv is not None and len(kv) >= 16:
            return kv[:16]
        return None

    _a_guids = {}
    _a_keep = []
    _a_drop = set()
    for _r in listA7:
        _k = _row_gid_key(objsA, _r)
        if _k is not None and _k in _a_guids:
            _a_drop.add(_r)
            log("底库卡片 %x 与 %x 是同一块白板（元数据 GUID 相同），保留前者、不接入后者" % (_r, _a_guids[_k]))
        else:
            _a_keep.append(_r)
            if _k is not None:
                _a_guids[_k] = _r
    listA7 = _a_keep
    dropB7 = set()
    _dropB_rec = set()
    for _r in listB7:
        _k = _row_gid_key(objsB, _r)
        if _k in _a_guids:
            dropB7.add(_r)
            _dropB_rec.add(_r)
            log("待并入库卡片 %x 与底库卡片 %x 是同一块白板（元数据 GUID 相同），保留底库版本、不重复接入图库"
                % (_r, _a_guids[_k]))
    newB7 = [x for x in listB7 if x not in setA7 and x not in dropB7]
    if listA7:
        merged7 = [listA7[0]] + newB7 + listA7[1:]
    elif newB7:
        merged7 = listB7
    else:
        merged7 = []
    log("融合后行链 %s（%d 张卡片）"
        % (" → ".join("%x" % x for x in merged7) or "(空)", len(merged7)))

    if merged7:
        n = len(merged7)
        av0 = M(_MRG_ROW_ANCHOR)
        if len(av0) == 81:
            tail = av0[80:81]
        elif len(av0) == 73:
            tail = av0[72:73]
        else:
            raise RuntimeError("行链锚点对象长度异常：%d" % len(av0))
        av = bytearray(av0[:64]) + b"\x00" * 16
        own = _mrg_q(av0, 0) >> 8
        struct.pack_into("<Q", av, 0, (own << 8) | 0x65)
        struct.pack_into("<Q", av, 7 * 8, (merged7[0] << 8) | (_mrg_q(av0, 7) & 0xFF))
        struct.pack_into("<Q", av, 8 * 8, (_MRG_ROW_ANCHOR << 8) | (_mrg_q(av0, 8) & 0xFF))
        struct.pack_into("<Q", av, 9 * 8, 0)
        setM(_MRG_ROW_ANCHOR, bytes(av) + tail)
        for idx, rid in enumerate(merged7):
            v = M(rid)
            if v is None:
                raise RuntimeError("行链节点 %x 不存在" % rid)
            nxt = merged7[(idx + 1) % n]
            prv = merged7[idx - 1]
            short_node = (idx == n - 1)
            if (len(v) not in (73, 81) or (_mrg_q(v, 0) >> 8) != _MRG_ROW_PAGE
                    or (v[0] & 0xFF) not in (0xE1, 0x61)):
                raise RuntimeError(
                    "行链对象 %x 不是白板列表的行节点（%d 字节/0x%02x/所属 0x%x），存档布局异常或两份存档不是同一套底库。"
                    % (rid, len(v), v[0] if v else 0, _mrg_q(v, 0) >> 8 if len(v) >= 8 else 0))
            if len(v) == 81:
                rec = _mrg_q(v, 9) >> 8
                tail = v[80:81]
            else:
                rec = _mrg_q(v, 8) >> 8
                tail = v[72:73]
            base = bytearray(v[:64])
            own = _mrg_q(v, 0) >> 8
            struct.pack_into("<Q", base, 0, (own << 8) | (0x61 if short_node else 0xE1))
            struct.pack_into("<Q", base, 7 * 8, (prv << 8) | (_mrg_q(v, 7) & 0xFF))
            if short_node:
                nv = bytes(base) + struct.pack("<Q", (rec << 8) | 0) + tail
                if len(nv) != 73:
                    raise RuntimeError("行节点 %x 重写后长度异常：%d" % (rid, len(nv)))
            else:
                nv = (bytes(base) + struct.pack("<Q", (nxt << 8) | 0)
                      + struct.pack("<Q", (rec << 8) | 0) + tail)
                if len(nv) != 81:
                    raise RuntimeError("行节点 %x 重写后长度异常：%d" % (rid, len(nv)))
            setM(rid, nv)

    # 9) 记录链
    setA5 = set(seqA5)
    _rec_keepA = set()
    for _r in listA7:
        _v = objsA.get(_r)
        if _v is None:
            continue
        _rec_keepA.add((_mrg_q(_v, 9) >> 8) if len(_v) == 81 else (_mrg_q(_v, 8) >> 8))
    _rec_dropA = set()
    for _r in _a_drop:
        _v = objsA.get(_r)
        if _v is None:
            continue
        _rp = (_mrg_q(_v, 9) >> 8) if len(_v) == 81 else (_mrg_q(_v, 8) >> 8)
        if _rp in setA5 and _rp not in _rec_keepA:
            _rec_dropA.add(_rp)
    if _rec_dropA:
        log("底库重复卡对应的记录节点不接入记录链：%s" % " ".join("%x" % x for x in sorted(_rec_dropA)))
        seqA5 = [x for x in seqA5 if x not in _rec_dropA]
    newB5 = []
    for _b in seqB5:
        if _b in setA5:
            continue
        if _b in _dropB_rec:
            continue
        newB5.append(_b)
    merged5 = (newB5 + list(seqA5)) if (seqA5 or newB5) else []
    log("融合后记录链 %s" % (" → ".join("%x" % x for x in merged5) or "(空)"))
    if merged5:
        m = len(merged5)
        for idx, rid in enumerate(merged5):
            v = M(rid)
            if v is None:
                raise RuntimeError("记录节点 %x 不存在" % rid)
            nxt = merged5[idx + 1] if idx + 1 < m else _MRG_REC_HEAD
            prv = merged5[idx - 1] if idx > 0 else _MRG_REC_HEAD
            newest = (idx == 0)
            if (len(v) not in (73, 81) or (_mrg_q(v, 0) >> 8) != _MRG_REC_PAGE
                    or (v[0] & 0xFF) not in (0xE5, 0x65)):
                raise RuntimeError(
                    "记录链对象 %x 不是白板记录链的节点（%d 字节/0x%02x/所属 0x%x），存档布局异常或两份存档不是同一套底库。"
                    % (rid, len(v), v[0] if v else 0, _mrg_q(v, 0) >> 8 if len(v) >= 8 else 0))
            if len(v) == 81:
                tail = v[80:81]
            else:
                tail = v[72:73]
            base = bytearray(v[:72])
            own = _mrg_q(v, 0) >> 8
            struct.pack_into("<Q", base, 0, (own << 8) | (0x65 if newest else 0xE5))
            struct.pack_into("<Q", base, 8 * 8, (nxt << 8) | (_mrg_q(v, 8) & 0xFF))
            if newest:
                nv = bytes(base) + tail
                if len(nv) != 73:
                    raise RuntimeError("记录节点 %x 重写后长度异常：%d" % (rid, len(nv)))
            else:
                nv = bytes(base) + struct.pack("<Q", (prv << 8) | 0) + tail
                if len(nv) != 81:
                    raise RuntimeError("记录节点 %x 重写后长度异常：%d" % (rid, len(nv)))
            setM(rid, nv)
        vh = bytearray(M(_MRG_REC_HEAD))
        if len(vh) == 73:
            vh = bytearray(vh[:72] + struct.pack("<Q", 0) + b"\x00")
        struct.pack_into("<Q", vh, 8 * 8, (merged5[0] << 8) | (_mrg_q(vh, 8) & 0xFF))
        struct.pack_into("<Q", vh, 9 * 8, (merged5[-1] << 8) | (_mrg_q(vh, 9) & 0xFF))
        vh[0] = (vh[0] & ~0xFF) | 0xE5
        setM(_MRG_REC_HEAD, bytes(vh))

    # 10) 表头持有者计数 & key0 水位
    holders = set()
    for src in (edgesA, puts):
        for k in src:
            if len(k) == 26 and int.from_bytes(k[:8], "big") == _MRG_REC_PAGE and k[16:18] == b"\x80\x00":
                holders.add(int.from_bytes(k[8:16], "big"))
    hv = bytearray(M(_MRG_HDR))
    struct.pack_into("<I", hv, len(hv) - 4, len(holders))
    setM(_MRG_HDR, bytes(hv))

    _maxid = max([cur] + [int.from_bytes(k, "big") for k in puts if len(k) == 8 and k != _MRG_KEY0])
    cur = max(cur, (_maxid + 0x10 + 0xF) & ~0xF)
    puts[_MRG_KEY0] = struct.pack("<QQ", cur, 0xFFFFFFFFFFFFFFF0)
    info = {
        "remapped": 0, "mp": {i: i for i in idsB}, "rows": merged7, "records": merged5,
        "skipped_row": skipped_base_row, "holders": len(holders),
        "edge_conflicts": edge_conf, "edges_skipped": edge_added,
    }
    return puts, info


def put_needed(va, vb):
    """同号非 GUID 对象是否需要被 B 的活版本覆盖（墓碑/旧版本 vs 活对象）。"""
    if va == vb:
        return False
    if len(va) != len(vb) or va[0] != vb[0]:
        return True
    # 同长度同类型：行/列/记录节点以 B 活版本为准（底库若是删卡墓碑，页指针/后继字段会不同）
    return True


def _merge_kv(A, B, log=None):
    """核心融合入口（v2.6.4）：自动判断两份存档是否同源，选择就地复活或改号隔离融合。"""
    log = log or (lambda m: None)
    objsA, edgesA, idxA, othA = _mrg_split(A)
    objsB, edgesB, idxB, othB = _mrg_split(B)
    if not objsA or not objsB:
        raise RuntimeError("本地库为空或无法解析，不能融合")
    for tag, objs in (("底库", objsA), ("待并入库", objsB)):
        if _MRG_ROW_ANCHOR not in objs or _MRG_REC_HEAD not in objs:
            raise RuntimeError("%s不是这份白板版本（20.11214.x）的本地库：缺少白板列表页对象" % tag)
    gen_a = _mrg_gen(objsA)
    gen_b = _mrg_gen(objsB)
    if gen_a != gen_b:
        legacy = "底库存档" if gen_a == "legacy" else "待并入库"
        raise RuntimeError(
            "两份存档的存储布局不同：%s 是较早版本的白板数据（旧版列表布局），另一份是当前版本（20.11214.x）的数据，"
            "不能直接融合。请先用已安装的 Microsoft Whiteboard 打开较早版本的那份库并新建或编辑一块白板（应用会自动"
            "升级为当前布局），保存后再融合；若两份存档原本来自不同电脑或不同次安装的底库，升级后仍可能因底库来源不同而无法融合。"
            % legacy)
    # 同源判定：同号 GUID 对象有没有 GUID 不同的（不同实体）
    diff_guid = 0
    for i, vb in objsB.items():
        if (i & 0xF) != 2 or len(vb) < 18:
            continue
        va = objsA.get(i)
        if va is not None and not ((i & 0xF) == 2 and len(va) >= 18 and va[:16] == vb[:16]):
            diff_guid += 1
    if diff_guid == 0:
        log("两份存档同源：同号 GUID 对象 GUID 全部一致，使用就地复活融合模式（不改号、拼桶链）")
        puts, info = _merge_kv_inplace(A, B, log)
        _fix_refcounts(A, puts, log)
        return puts, info
    log("两份存档不同源：%d 个同号 GUID 对象 GUID 不同，使用改号隔离融合模式" % diff_guid)
    puts, info = _merge_kv_legacy(A, B, log)
    _fix_refcounts(A, puts, log)
    return puts, info


def _looks_like_merge_store(p):
    """目录像不像一份可以直接融合的 LevelDB 库（要有 MANIFEST 和至少一个数据文件）。"""
    if not os.path.isdir(p):
        return False
    try:
        names = os.listdir(p)
    except OSError:
        return False
    has_man = any(n.upper().startswith("MANIFEST-") for n in names)
    has_data = any(n.lower().endswith((".ldb", ".log", ".sst")) for n in names)
    return has_man and has_data


def _locate_merge_store(src):
    """把用户给的路径（库目录 / 备份存档目录 / 备份 zip / 迁移包）解析成库目录。

    返回 (库目录, 临时目录或 None)；临时目录由调用方用 cleanup_archive 清理。
    """
    if not src or not str(src).strip():
        raise ValueError("未指定存档路径")
    src = str(src).strip().strip('"')
    if os.path.isdir(src):
        if _looks_like_merge_store(src):
            return os.path.abspath(src), None
        if not os.path.isfile(os.path.join(src, MANIFEST_NAME)):
            # 备份根目录下没有 manifest.json 时也试着找 store/ 子目录
            sd = os.path.join(src, "store")
            if not os.path.isdir(sd) and not _looks_like_store(src):
                raise ValueError("这个目录里没有白板本地库：%s" % src)
    root, tmp = load_archive(src)
    try:
        cands = []
        sd = os.path.join(root, "store")
        if os.path.isdir(sd):
            for pkg in sorted(os.listdir(sd)):
                pd = os.path.join(sd, pkg)
                if not os.path.isdir(pd):
                    continue
                for name in sorted(os.listdir(pd)):
                    d = os.path.join(pd, name)
                    if _looks_like_merge_store(d):
                        cands.append(d)
        if not cands:
            for dp, _dn, fns in os.walk(root):
                if _looks_like_merge_store(dp):
                    cands.append(dp)
        if not cands:
            raise ValueError("这个存档里没有白板本地库：%s" % src)
        def _rank(p):
            pkg = os.path.basename(os.path.dirname(p)).lower()
            name = os.path.basename(p)
            p0 = 0 if pkg == "microsoft.whiteboard_8wekyb3d8bbwe" else (2 if "optimized" in pkg else 1)
            return (p0, 0 if re.match(r"^SURFACE-[\d.]+$", name, re.I) else 1, p)

        cands.sort(key=_rank)
        return cands[0], tmp
    except Exception:
        cleanup_archive(tmp)
        raise


def merge_store(base_dir, extra_dir, out_dir=None, log=None):
    """把 extra_dir 这份库融合进 base_dir 这份库，生成一份新的完整库（两份输入都不动）。

    返回统计字典；out_dir 是写出的新库目录（默认放到 文档\\MSWB-存档\\MSWB-Merged-<时间>\\<库名>）。
    """
    log = log or (lambda m: None)
    base_dir = os.path.abspath(base_dir)
    extra_dir = os.path.abspath(extra_dir)
    for tag, d in (("底库", base_dir), ("待并入库", extra_dir)):
        if not _looks_like_merge_store(d):
            raise RuntimeError("%s不是白板本地库目录：%s" % (tag, d))
    with _phase(0.0, 1.0):
        _prog(0.02, "read")
        A = read_leveldb(base_dir)
        if not A:
            raise RuntimeError("底库读不出任何数据：%s" % base_dir)
        _prog(0.14, "read")
        B = read_leveldb(extra_dir)
        if not B:
            raise RuntimeError("待并入库读不出任何数据：%s" % extra_dir)
        _prog(0.28, "merge")
        puts, info = _merge_kv(A, B, log=log)
        _prog(0.55, "write")
        if out_dir is None:
            root = os.path.join(default_out_dir(), "MSWB-Merged-%s" % now_stamp())
            k = 2
            while os.path.exists(root):
                root = os.path.join(default_out_dir(), "MSWB-Merged-%s-%d" % (now_stamp(), k))
                k += 1
            out_dir = os.path.join(root, os.path.basename(base_dir.rstrip("\\/")))
        else:
            out_dir = os.path.abspath(out_dir)
        if os.path.exists(out_dir) and os.listdir(out_dir):
            raise RuntimeError("输出目录已存在且不为空，请换一个输出位置：%s" % out_dir)
        ensure_dir(out_dir)
        _prog(0.60, "write")
        for name in os.listdir(base_dir):
            if name.upper() in ("LOCK", "LOG", "LOG.OLD"):
                continue
            sp = os.path.join(base_dir, name)
            dp = os.path.join(out_dir, name)
            if os.path.isdir(sp):
                shutil.copytree(sp, dp, dirs_exist_ok=True)
            else:
                shutil.copy2(sp, dp)
        _prog(0.72, "write")
        append_objects(out_dir, puts, log=None)
        _prog(0.86, "verify")
        # 回读复核：所有写入的键都在，水位正确
        chk = read_leveldb(out_dir)
        miss = sum(1 for k, v in puts.items() if chk.get(k) != v)
        if miss:
            raise RuntimeError("写出后复核失败：有 %d 个键与预期不一致，请勿使用这份输出：%s"
                               % (miss, out_dir))
        _prog(1.0, "done")
        log("融合完成：写出 %d 个键（其中并入库 %d 个），回读复核一致" % (len(puts), len(B)))
        return {
            "out": out_dir, "base": base_dir, "extra": extra_dir,
            "keys_base": len(A), "keys_extra": len(B), "keys_out": len(chk),
            "puts": len(puts), "remapped": info["remapped"],
            "rows": info["rows"], "records": info["records"],
            "cards": len(info["rows"]), "holders": info["holders"],
            "skipped_row": info["skipped_row"], "edge_conflicts": info["edge_conflicts"],
            "edges_skipped": info.get("edges_skipped", 0),
        }


def _do_merge_unused_placeholder():
    pass


def do_merge(src_a, src_b, out=None, log=None):
    """融合两份存档。

    src_a / src_b 各自可以是：本地库目录、备份存档目录（含 manifest.json）、备份 zip、迁移包。
    两份输入都不会被改动；融合结果写到 out（默认 文档\\MSWB-存档\\MSWB-Merged-<时间>）下的
    同名库目录里。返回统计字典（含 out / root / cards / remapped ...）。
    """
    log = log or (lambda m: None)
    with _phase(0.0, 1.0):
        _prog(0.02, "prepare")
        sa, ta = _locate_merge_store(src_a)
        try:
            sb, tb = _locate_merge_store(src_b)
            try:
                if out is None or not str(out).strip():
                    root = os.path.join(default_out_dir(), "MSWB-Merged-%s" % now_stamp())
                    k = 2
                    while os.path.exists(root):
                        root = os.path.join(default_out_dir(), "MSWB-Merged-%s-%d" % (now_stamp(), k))
                        k += 1
                else:
                    root = os.path.abspath(str(out).strip().strip('"'))
                target = os.path.join(root, os.path.basename(sa))
                log("底库：%s" % sa)
                log("待并入：%s" % sb)
                res = merge_store(sa, sb, out_dir=target, log=log)
                res["root"] = root
                return res
            finally:
                cleanup_archive(tb)
        finally:
            cleanup_archive(ta)


def _default_live_store():
    """本机正在用的官方白板本地库（优先主包，而不是改版包的副本）。"""
    stores = find_stores()
    if not stores:
        return None

    def rank(s):
        pkg = (s.get("package") or "").lower()
        if pkg == "microsoft.whiteboard_8wekyb3d8bbwe":
            p0 = 0
        elif "optimized" in pkg:
            p0 = 2
        else:
            p0 = 1
        return (p0, -s.get("ldb_count", 0), -s.get("bytes", 0))

    return sorted(stores, key=rank)[0]


def apply_merged_store(merged_dir, target=None, yes=False, force=False, log=None):
    """把融合好的库写进本机白板（先自动备份当前库，可回滚）。

    这是唯一会改动本机数据的融合相关操作：会先把现有库另存为
    <库名>.pre-restore-<时间>，再整库替换。需要 yes=True 明确确认。
    """
    log = log or (lambda m: None)
    merged_dir = os.path.abspath(merged_dir)
    if not _looks_like_merge_store(merged_dir):
        raise RuntimeError("不是融合好的白板本地库目录：%s" % merged_dir)
    if not yes:
        raise RuntimeError("写入本机白板会替换当前本地库，需要确认（--yes）")
    s = _default_live_store()
    if not s:
        raise RuntimeError("未检测到本机 Microsoft Whiteboard 本地库：请先安装官方白板并至少启动过一次")
    if target:
        base = _pack_base(s["package"], target)
        name = resolve_store_name(base, s["name"], log)
        dest = os.path.join(base, name)
    else:
        dest = s["path"]
    lock = os.path.join(dest, "LOCK")
    busy = False
    if os.path.isfile(lock):
        try:
            with open(lock, "r+b"):
                pass
        except Exception:
            busy = True
    if busy and not force:
        raise RuntimeError("本地库正在被白板应用使用（LOCK 被占用）：%s。"
                           "请先完全退出 Microsoft Whiteboard，或加 --force 强制继续。" % dest)
    with _phase(0.0, 1.0):
        _prog(0.05, "savepoint")
        log("目标库：%s" % dest)
        if os.path.isdir(dest):
            safety_copy(dest, log)
        ensure_dir(dest)
        _prog(0.35, "write")
        try:
            n, stuck = replace_store(merged_dir, dest, log)
        except Exception:
            raise
        _prog(0.90, "recheck")
        chk = read_leveldb(dest)
        if not chk:
            raise RuntimeError("写入后读不出数据，请用还原点回退：%s.pre-restore-*" % dest)
        _prog(1.0, "done")
        log("已写入 %d 个文件（旧文件未删掉 %d 个）" % (n, stuck))
        return {"dest": dest, "files": n, "stuck": stuck, "keys": len(chk)}


_WEIRD_CHARS = set(")*}{~@^<>|`\\")


def _likely_text(s, min_len=8):
    """判断一段解码结果像不像人写的字。

    要求：够长、字母/汉字占比高、含 4 个以上连续字母或 2 个以上连续汉字、
    并且不能满是括号星号之类的符号——这样能把二进制噪声筛掉。
    """
    if len(s) < min_len:
        return False
    letters = sum(1 for c in s if c.isalpha())
    if letters < 4 or letters / float(len(s)) < 0.55:
        return False
    if not (re.search(r"[A-Za-z]{4,}", s) or re.search(r"[\u4e00-\u9fff]{2,}", s)):
        return False
    weird = sum(1 for c in s if c in _WEIRD_CHARS)
    if weird > max(1, len(s) * 0.08):
        return False
    return True


def extract_strings(data, min_len=4):
    """从二进制里抽取可读文本。

    三条保守规则，宁可少抽也不造假：
      1) ASCII 可打印串（要求字母占比够高，过滤二进制噪声）；
      2) UTF-8 里成串的汉字（随机二进制几乎不可能连续构成合法三字节汉字）；
      3) 仅当零字节占比很高（确实是 UTF-16 文本区）时，再按 UTF-16LE 解一遍，
         而且只接受纯英文/数字结果——避免把随机字节解成假汉字。
    """
    import html as _html
    out = []

    for m in re.finditer(rb"[\x20-\x7e]{%d,}" % min_len, data):
        s = m.group().decode("ascii")
        if _likely_text(s):
            out.append(s)

    for m in re.finditer(rb"(?:[\x20-\x7e]|[\xe3-\xe9][\x80-\xbf]{2}){4,}", data):
        try:
            s = m.group().decode("utf-8")
        except Exception:
            continue
        if any("\u4e00" <= c <= "\u9fff" for c in s) and _likely_text(s):
            out.append(s)

    if data.count(0) >= len(data) * 0.4:
        try:
            s16 = data.decode("utf-16-le", "ignore")
        except Exception:
            s16 = ""
        for m in re.finditer(r"[\x20-\x7e]{5,}", s16):
            s = m.group().strip()
            if _likely_text(s):
                out.append(s)

    # 富文本 <p>…</p>（白板文本对象常见形态）
    for m in re.finditer(rb"<p[^>]*>(.{0,4000}?)</p>", data, re.S):
        try:
            t = _html.unescape(re.sub(rb"<[^>]+>", b"", m.group(1)).decode("utf-8", "replace")).strip()
        except Exception:
            continue
        if len(t) >= 2:
            out.append(t)
    return out


def extract_richtext(blobs, min_len=2):
    """专门抽 <p> 富文本（最像白板里真实文字的部分）。"""
    import html as _html
    out = []
    for raw in blobs:
        for m in re.finditer(rb"<p[^>]*>(.{0,8000}?)</p>", raw, re.S):
            t = re.sub(rb"<[^>]+>", b"", m.group(1)).decode("utf-8", "replace")
            t = _html.unescape(t).strip()
            if len(t) >= min_len:
                out.append(t)
    return out


# =============================================================================
# 3. .whiteboard 解析（Fluid ODSP 容器 + SharedTree）
# =============================================================================
TYPE_NAMES = {
    "4607a883-8309-4839-9a83-875ccaca7e8d": "Board 白板根",
    "3232c460-343e-486b-8e21-df0f5b0f0126": "Paper 纸张/背景",
    "89d20bb0-91a1-4271-8787-c7d971a98f60": "Timer 计时器",
    "eeaea214-6a1f-4a3c-b4cf-ef38202af8d8": "VotingSessionInfo 投票",
    "ec9be0f3-fe07-4c97-8041-7b6498986b21": "Blueprint 模板",
    "e3e204d1-c1bc-57bc-b2a5-73d5dccb49f6": "SurItem 画布对象基类",
    "ff42e2b3-c846-44e6-934e-51463fc34d7d": "SurShape 形状",
    "e2eb1352-ea16-46ae-8c04-f2c20cfb474a": "SurPlainText 文本",
    "755697df-0ff8-5f2f-85a7-fe0e917d544a": "SurImg 图片",
    "c04f6a86-57ad-41a5-987c-7da40f076f7b": "SurGroup 组合",
    "b411b923-3baf-5d9b-afe1-3ae7cb671172": "SurSqink 墨迹",
    "5513b186-c137-5b0e-af1d-6cf4ddf06042": "SurSqtxt 方形文本",
    "99746e04-8d11-48bd-bcc1-761231422384": "SurSticker 贴纸",
    "05fd3a74-ad3c-566d-a631-bc8a8627a742": "SurList 列表",
    "346f7b83-5c80-4f88-b7ff-171b3f268189": "SurConnector 连接线",
    "5b127477-e64e-4144-a3f1-d341dedb61ae": "SurLineProps 线属性",
    "9f93fb81-279b-47d5-bbf8-3c37dbe0fb34": "SurFillProps 填充属性",
    "9e8d48f0-89d6-584e-81ae-5dc1a6c4b276": "SurHyperlink 超链接",
    "e91bf156-43d5-4bb8-89dc-74f23d78657f": "SurPaper 纸面",
    "3792af56-b090-5388-b872-932d7b678f72": "KernelMain 内核主字段",
    "e5bf7079-f6a0-5230-a006-266256be2cb8": "KernelSpan 文本段",
    "6f1f81ab-5a90-5778-bec6-834dd609e88d": "KernelPara 文本段",
    "0d9fce78-6659-5cc6-b7f5-3865cee3e683": "KernelFolio 文本页",
    "8c89d0ba-11bf-529a-b777-1c2c4f5af029": "KernelStringLit 字符串",
    "7635ba32-b3d3-5ab9-85c1-3bc81c6f7274": "KernelIntLit 整数",
    "51c58718-47b9-4fe4-ad46-56312f3b9e86": "SharedTree 文档根",
    "c48eea6d-ae8d-5427-851e-6becfd9bfba4": "形状:Cubic 矩形",
    "b2362728-4c1e-518f-be86-f2b693f7de96": "形状:SlantedCubic 斜矩形",
    "1101b97f-e306-5801-9fb5-bcc786a37987": "形状:Triangular 三角",
    "117835de-ff87-55b5-80f1-e2dd8165b9b3": "形状:WideRule 宽线",
    "4d3677ad-de7c-5f5b-8b7c-f86c2d187d2d": "形状:Dot 圆点",
    "c9bfd69f-ef42-54b3-8986-86b4c8d12008": "形状:CompactRule 细线",
    "9c59a5b7-56a6-5a7b-b175-087d5c97bd49": "形状:Graph 曲线",
    "260365d4-673e-5de9-a028-f3de409641e0": "形状:Neutral 中性",
}


def type_label(uuid):
    if not isinstance(uuid, str):
        return str(uuid)
    return TYPE_NAMES.get(uuid.lower(), uuid[:8] + "…")


class Whiteboard(object):
    """微软 .whiteboard 文件（Fluid 容器）。"""

    def __init__(self, path):
        self.path = path
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            self.data = json.load(f)
        if not isinstance(self.data, dict) or not isinstance(self.data.get("trees"), list):
            raise ValueError("不是微软 .whiteboard（缺少 trees 字段）")
        self.summary = None
        self.blobs = {}
        self._decode()

    def _decode(self):
        blobs = self.data.get("blobs")
        if not isinstance(blobs, list):
            blobs = []
        for b in blobs:
            if not isinstance(b, dict):
                continue
            try:
                if b.get("encoding") == "base64":
                    raw = base64.b64decode(b.get("content") or "")
                else:
                    c = b.get("content")
                    raw = c.encode() if isinstance(c, str) else b""
            except Exception:
                continue
            bid = b.get("id", "?")
            if not isinstance(bid, str):
                bid = str(bid)
            self.blobs[bid] = raw
            try:
                j = json.loads(raw)
            except Exception:
                continue
            if isinstance(j, dict) and "currentTree" in j:
                self.summary = j

    @staticmethod
    def _traits(node):
        t = node.get("traits")
        return t if isinstance(t, dict) else {}

    # --- 结构 ---
    def entries(self):
        out = []
        for t in self.data.get("trees") or []:
            if not isinstance(t, dict):
                continue
            ents = t.get("entries")
            if isinstance(ents, list):
                out.extend(e for e in ents if isinstance(e, dict))
        return out

    def root(self):
        return (self.summary or {}).get("currentTree")

    def iter_nodes(self, node=None, depth=0, parent=None):
        """深度优先遍历 SharedTree 节点。"""
        if node is None:
            node = self.root()
        if not isinstance(node, dict):
            return
        yield depth, parent, node
        for label, children in self._traits(node).items():
            if isinstance(children, list):
                for c in children:
                    if isinstance(c, dict):
                        for item in self.iter_nodes(c, depth + 1, (node, label)):
                            yield item

    def stats(self):
        c = Counter()
        total = 0
        for depth, parent, n in self.iter_nodes():
            total += 1
            traits = tuple(sorted(self._traits(n).keys()))
            defn = n.get("definition")
            c[(defn if isinstance(defn, str) else None, traits)] += 1
        return total, c

    def canvas_items(self):
        """返回 Board 根节点下 boardItems 里的一级对象。"""
        root = self.root()
        for _depth, _p, n in self.iter_nodes(root):
            defn = n.get("definition")
            if isinstance(defn, str) and defn.lower() == "4607a883-8309-4839-9a83-875ccaca7e8d":
                items = self._traits(n).get("boardItems")
                if not isinstance(items, list):
                    return []
                return [x for x in items if isinstance(x, dict)]
        return []

    def strings(self, min_len=2):
        out = []

        def walk(v):
            if isinstance(v, str):
                if len(v) >= min_len:
                    out.append(v)
            elif isinstance(v, dict):
                for kk, vv in v.items():
                    walk(vv)
            elif isinstance(v, list):
                for vv in v:
                    walk(vv)

        for node in self.root() and [self.root()] or []:
            walk(node)
        return out

    def text_content(self):
        """尽力抽取可读文本：SharedTree 里的字符串 + blob 里的字符串。"""
        seen, out = set(), []
        for s in self.strings(3):
            if s not in seen and not re.match(r"^[0-9a-fA-F-]{20,}$", s):
                seen.add(s)
                out.append(s)
        return out

    def media(self):
        """blob 里内嵌的图片等二进制资源。"""
        out = []
        for bid, raw in self.blobs.items():
            if raw[:8] == b"\x89PNG\r\n\x1a\n":
                out.append((bid, "png", raw))
            elif raw[:3] == b"\xff\xd8\xff":
                out.append((bid, "jpg", raw))
        return out

    def summary_info(self):
        total, types = self.stats()
        items = self.canvas_items()
        blobs = self.data.get("blobs")
        ops = self.data.get("ops")
        edits = (self.summary or {}).get("edits")
        return {
            "path": os.path.abspath(self.path),
            "size": os.path.getsize(self.path),
            "container_id": self.data.get("id"),
            "trees": len(self.data.get("trees") or []),
            "entries": len(self.entries()),
            "blobs": len(blobs) if isinstance(blobs, list) else 0,
            "ops": len(ops) if isinstance(ops, list) else 0,
            "tree_version": (self.summary or {}).get("version"),
            "edits": len(edits) if isinstance(edits, list) else 0,
            "nodes": total,
            "canvas_items": len(items),
            "types": [{"uuid": k[0], "name": type_label(k[0]), "traits": list(k[1]), "count": v}
                      for k, v in types.most_common()],
            "media": [{"id": i, "kind": k, "bytes": len(r)} for i, k, r in self.media()],
        }

    # --- 导出 ---
    def export_ir(self):
        """无损中间表示：容器原文 + 树 + 解出的 blob。"""
        return {
            "format": "mswb-ir/1",
            "source": os.path.basename(self.path),
            "container": self.data,
            "blob_index": {k: {"bytes": len(v), "sha256": hashlib.sha256(v).hexdigest()}
                           for k, v in self.blobs.items()},
        }

    def export_svg(self):
        """尽力把画布内容画成 SVG。

        目前可靠支持的几何来源：payload._svg2wb（本工具族生成的文件）。
        微软原生文件的对象几何存放在未公开的内核字段里，这里只能给出空板 + 文本注记。
        """
        items = self.canvas_items()
        shapes = []
        for it in items:
            pl = it.get("payload")
            if isinstance(pl, dict) and isinstance(pl.get("_svg2wb"), dict):
                shapes.append(pl["_svg2wb"])
        if not shapes:
            return None

        def _f(v, d=0.0):
            try:
                return float(v)
            except (TypeError, ValueError):
                return d

        minx = min(_f(s.get("x")) for s in shapes)
        miny = min(_f(s.get("y")) for s in shapes)
        maxx = max(_f(s.get("x")) + _f(s.get("width"), 1.0) for s in shapes)
        maxy = max(_f(s.get("y")) + _f(s.get("height"), 1.0) for s in shapes)
        w, h = max(1, maxx - minx), max(1, maxy - miny)
        parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="%d %d %d %d" '
                 'width="%d" height="%d">' % (minx - 20, miny - 20, w + 40, h + 40, w + 40, h + 40),
                 '<rect x="%d" y="%d" width="%d" height="%d" fill="#ffffff"/>'
                 % (minx - 20, miny - 20, w + 40, h + 40)]
        for s in shapes:
            if s.get("kind") == "text":
                parts.append('<text x="%s" y="%s" font-size="%s" fill="%s">%s</text>'
                             % (s.get("x", 0), s.get("y", 0), s.get("fontSize", 14),
                                s.get("fill", "#000"), _xml_escape(str(s.get("text", "")))))
            else:
                parts.append('<rect x="%s" y="%s" width="%s" height="%s" rx="%s" fill="%s" stroke="%s"/>'
                             % (s.get("x", 0), s.get("y", 0), s.get("width", 1), s.get("height", 1),
                                s.get("rx", 0), s.get("fill", "none"), s.get("stroke") or "none"))
        parts.append("</svg>")
        return "\n".join(parts)

    def rebuild_bytes(self):
        """按容器原文重新序列化（无损往返）。"""
        return json.dumps(self.data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def _xml_escape(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))


def find_browser():
    cands = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        os.path.expandvars(r"%LOCALAPPDATA%\Google\Chrome\Application\chrome.exe"),
    ]
    for c in cands:
        if os.path.isfile(c):
            return c
    return None


def svg_to_png(svg_path, png_path, width=1600, height=1200, timeout=90):
    """用本机 Edge/Chrome 无头模式把 SVG 渲染成 PNG（无需第三方库）。

    先渲染到同目录临时文件，确认结果有效后再替换目标文件；失败时不会误把旧图当作渲染结果。
    """
    exe = find_browser()
    if not exe:
        return False, "未找到 Edge/Chrome，无法渲染 PNG"
    svg_path = os.path.abspath(svg_path)
    if not os.path.isfile(svg_path):
        return False, "找不到 SVG 文件：%s" % svg_path
    png_path = os.path.abspath(png_path)
    out_dir = os.path.dirname(png_path) or "."
    ensure_dir(out_dir)
    html = ('<html><head><meta charset="utf-8"><style>html,body{margin:0;background:#fff}'
            'img{width:100vw;height:100vh;object-fit:contain}</style></head>'
            '<body><img src="%s"></body></html>' % quote(os.path.basename(svg_path)))
    hp = svg_path + ".preview.html"
    fd, tmp_png = tempfile.mkstemp(prefix=".mswb_render_", suffix=".png", dir=out_dir)
    os.close(fd)
    try:
        with open(hp, "w", encoding="utf-8") as f:
            f.write(html)
        try:
            os.remove(tmp_png)          # 让浏览器自己创建输出文件
        except OSError:
            pass
        url = "file:///" + quote(hp.replace("\\", "/"), safe="/:")
        cmd = [exe, "--headless=new", "--disable-gpu", "--hide-scrollbars",
               "--virtual-time-budget=10000",
               "--window-size=%d,%d" % (width, height),
               "--screenshot=" + tmp_png,
               url]
        try:
            subprocess.run(cmd, capture_output=True, timeout=timeout)
        except Exception as e:  # noqa: BLE001
            return False, "渲染失败：%s" % e
        if not (os.path.isfile(tmp_png) and os.path.getsize(tmp_png) > 2048):
            return False, "渲染结果为空（SVG 可能没有可见内容）"
        try:
            os.replace(tmp_png, png_path)
        except OSError as e:
            return False, "无法写入 PNG（%s）" % e
        return True, png_path
    finally:
        for p in (hp, tmp_png):
            try:
                if os.path.isfile(p):
                    os.remove(p)
            except OSError:
                pass


# =============================================================================
# 4. 白板文件甄别（真 Fluid 容器 / 自造合成 / 损坏）
# =============================================================================
# 判据只依赖文件自身可验证的结构，不猜来源：
#   1) 能不能当 Fluid ODSP 快照解开（trees + blobs + ops，且 <ds>/root/channels/<id>/header 指向一个 blob）
#   2) header blob 能不能解成 SharedTree 1.0 快照（version 0.0.2 + currentTree + definition）
#   3) 快照里的画布对象带不带原生内核字段（KernelMain / Sqink / ImgTraits …）
#   4) 有没有合成工具的指纹（payload._svg2wb）
KERNEL_MARKERS = ("KernelMain", "SurSqink", "Sqink", "SurShape", "ImgTraits",
                  "TextTraits", "SurPlainText", "SurImg", "SurGroup")
SYNTH_MARKERS = ("_svg2wb",)

VERDICT_TEXT = {
    "native": "原生格式（结构完整 + 带内核对象字段）",
    "synthetic": "自造/合成文件（格式合规，但不是应用导出的对象）",
    "container-only": "只有容器外壳（快照缺失或解不开）",
    "corrupt": "无法解析（不是 Fluid 容器）",
    "not-fluid": "不是 .whiteboard（可能是别的格式或已损坏）",
}

VERDICT_TEXT_EN = {
    "native": "Native format (complete structure with kernel object fields)",
    "synthetic": "Synthetic file (valid structure, but objects were not exported by the app)",
    "container-only": "Container shell only (snapshot missing or undecodable)",
    "corrupt": "Unparseable (not a Fluid container)",
    "not-fluid": "Not a .whiteboard file (another format or damaged)",
}


def classify_board_file(path, lang="zh-CN"):
    """甄别一个 .whiteboard：返回结构证据 + 判定。"""
    en = _is_en(lang)
    vt = VERDICT_TEXT_EN if en else VERDICT_TEXT

    def tr(zh, en_text):
        return en_text if en else zh

    try:
        fsize = os.path.getsize(path)
    except OSError:
        fsize = 0
    res = {
        "path": os.path.abspath(path),
        "size": fsize,
        "verdict": "corrupt",
        "verdict_text": "",
        "evidence": [],
        "container_id": None,
        "entries": 0,
        "paths": [],
        "has_protocol": False,
        "has_component": False,
        "header_blob": None,
        "snapshot": False,
        "snapshot_version": None,
        "nodes": 0,
        "canvas_items": 0,
        "kernel_hits": [],
        "synthetic_hits": [],
        "media": 0,
        "texts": [],
    }
    ev = res["evidence"]
    _prog(0.05, "analyze")
    try:
        with open(path, "rb") as f:
            head = f.read(4)
    except OSError as e:
        res["verdict"] = "not-fluid"
        ev.append(tr("读不了文件：%s" % e, "Cannot read file: %s" % e))
        res["verdict_text"] = vt["not-fluid"]
        return res

    if head[:2] == b"\xff\xd8" or head[:4] == b"\x89PNG":
        res["verdict"] = "not-fluid"
        ev.append(tr("开头是图片头（JPEG/PNG），不是 JSON 容器",
                     "Starts with an image header (JPEG/PNG); not a JSON container"))
        res["verdict_text"] = vt["not-fluid"]
        return res
    if head[:2] == b"II" or head[:4] == b"MM\x00*":
        res["verdict"] = "not-fluid"
        ev.append(tr("开头是 TIFF 头，属于另一款白板的存档",
                     "Starts with a TIFF header; belongs to another whiteboard app"))
        res["verdict_text"] = vt["not-fluid"]
        return res
    if head[:1] != b"{":
        res["verdict"] = "not-fluid"
        ev.append(tr("开头不是 '{'，不是 JSON/Fluid 容器",
                     "Does not start with '{'; not a JSON/Fluid container"))
        res["verdict_text"] = vt["not-fluid"]
        return res

    try:
        wb = Whiteboard(path)
    except Exception as e:
        res["verdict"] = "corrupt"
        ev.append(tr("JSON 解析失败：%s" % e, "JSON parse failed: %s" % e))
        res["verdict_text"] = vt["corrupt"]
        return res

    d = wb.data
    _prog(0.35, "analyze")
    res["container_id"] = d.get("id")
    ents = wb.entries()
    res["entries"] = len(ents)
    paths = [str(e.get("path") or "") for e in ents]
    res["paths"] = paths
    ev.append(tr("容器 id：%s" % (d.get("id") or "（缺）"),
                 "Container id: %s" % (d.get("id") or "(missing)")))
    _trees, _blobs, _ops = d.get("trees"), d.get("blobs"), d.get("ops")
    ev.append(tr("trees/entries/blobs/ops：%d / %d / %d / %d",
                 "trees/entries/blobs/ops: %d / %d / %d / %d")
              % (len(_trees) if isinstance(_trees, list) else 0, len(ents),
                 len(_blobs) if isinstance(_blobs, list) else 0,
                 len(_ops) if isinstance(_ops, list) else 0))

    res["has_protocol"] = any(p == ".protocol/attributes" for p in paths)
    res["has_component"] = any(p.endswith("/.component") for p in paths)
    hdr_paths = [p for p in paths if p.endswith("/header")]
    if hdr_paths:
        res["header_blob"] = hdr_paths[0]
    ev.append(tr("协议属性：%s；ds 组件：%s；header 通道：%s",
                 "Protocol attributes: %s; ds component: %s; header channel: %s")
              % (tr("有", "yes") if res["has_protocol"] else tr("无", "no"),
                 tr("有", "yes") if res["has_component"] else tr("无", "no"),
                 hdr_paths[0] if hdr_paths else tr("无", "none")))

    snap = wb.summary
    if isinstance(snap, dict):
        res["snapshot"] = True
        res["snapshot_version"] = snap.get("version")
        ct = snap.get("currentTree")
        ct_def = ct.get("definition") if isinstance(ct, dict) else None
        edits = snap.get("edits")
        ev.append(tr("SharedTree 快照：version=%s，根 definition=%s，edits=%d",
                     "SharedTree snapshot: version=%s, root definition=%s, edits=%d")
                  % (snap.get("version"), str(ct_def)[:36],
                     len(edits) if isinstance(edits, list) else 0))
    else:
        ev.append(tr("没有可解出的 SharedTree 快照（header blob 不存在或不是快照 JSON）",
                     "No decodable SharedTree snapshot (header blob missing or not snapshot JSON)"))

    if res["snapshot"]:
        total, _types = wb.stats()
        _prog(0.75, "analyze")
        res["nodes"] = total
        res["canvas_items"] = len(wb.canvas_items())
        ev.append(tr("树节点：%d；boardItems 一级对象：%d",
                     "Tree nodes: %d; top-level boardItems objects: %d")
                  % (total, res["canvas_items"]))
        blob_text = b""
        for raw in wb.blobs.values():
            blob_text += raw[:2_000_000]
        text = blob_text.decode("utf-8", "ignore")
        res["kernel_hits"] = [m for m in KERNEL_MARKERS if m in text]
        res["synthetic_hits"] = [m for m in SYNTH_MARKERS if m in text]
        if res["kernel_hits"]:
            ev.append(tr("快照里出现原生内核字段：%s",
                         "Native kernel fields found in snapshot: %s")
                      % (", " if en else "、").join(res["kernel_hits"][:6]))
        else:
            ev.append(tr("快照里没有任何原生内核字段（KernelMain/Sqink/ImgTraits…）",
                         "No native kernel fields in snapshot (KernelMain/Sqink/ImgTraits…)"))
        if res["synthetic_hits"]:
            ev.append(tr("发现合成工具指纹：payload.%s" % "、".join(res["synthetic_hits"]),
                         "Synthetic tool fingerprints found: payload.%s"
                         % ", ".join(res["synthetic_hits"])))
        media = wb.media()
        res["media"] = len(media)
        if media:
            ev.append(tr("内嵌媒体：%s" % "、".join("%s(%s)" % (k, human_size(len(r)))
                                                   for _i, k, r in media),
                         "Embedded media: %s" % ", ".join("%s(%s)" % (k, human_size(len(r)))
                                                          for _i, k, r in media)))
        try:
            texts = [t for t in wb.text_content() if len(t.strip()) >= 4][:8]
            res["texts"] = texts
            if texts:
                ev.append(tr("可读文本：%s" % " / ".join(t.strip()[:30] for t in texts[:4]),
                             "Readable text: %s" % " / ".join(t.strip()[:30] for t in texts[:4])))
        except Exception:
            pass

    # 判定
    if not res["snapshot"]:
        res["verdict"] = "container-only" if (res["has_protocol"] or res["has_component"]) else "corrupt"
    elif res["synthetic_hits"]:
        res["verdict"] = "synthetic"
    elif res["kernel_hits"]:
        res["verdict"] = "native"
    elif res["canvas_items"] == 0:
        res["verdict"] = "container-only"
    else:
        res["verdict"] = "synthetic"
    res["verdict_text"] = vt[res["verdict"]]
    _prog(1.0, "done")
    return res


# =============================================================================
# 5. 备份 / 校验 / 恢复
# =============================================================================
def _collect_store_files(store_dir):
    """列出库里需要备份的文件。LOCK/LOG 是 LevelDB 的锁与诊断日志，不含数据，跳过。"""
    items = []
    for dirpath, _dirnames, filenames in os.walk(store_dir):
        for fn in filenames:
            if fn.upper() in ("LOCK", "LOG"):
                continue
            p = os.path.join(dirpath, fn)
            try:
                st = os.stat(p)
            except OSError:
                continue
            items.append((p, st.st_size, int(st.st_mtime)))
    return items


def do_backup(out_root=None, stores=None, board_files=None, make_zip=True,
              progress=None, include_documents=True, keep_max=None):
    """创建一份完整备份，返回 (归档目录, 压缩包路径或 None, index 字典)。

    任一文件复制失败、没有本地库、存档名冲突等情况都会清理本次已写入的内容并报错，
    不保留不完整的存档。keep_max 为存档保留数量（None 取设置，0 不清理）。
    """
    out_root = out_root or default_out_dir()
    ensure_dir(out_root)
    log = progress or (lambda msg: None)
    _prog(0.0, "prepare")
    stamp = now_stamp()
    arc = os.path.join(out_root, "%s-%s" % (ARCHIVE_TAG, stamp))
    dup = 2
    while os.path.exists(arc) or os.path.exists(arc + ".zip"):
        arc = os.path.join(out_root, "%s-%s-%d" % (ARCHIVE_TAG, stamp, dup))
        dup += 1
    ensure_dir(arc)

    manifest = []
    index = {
        "tool": TOOL, "version": VERSION, "kind": "mswb-backup",
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "machine": os.environ.get("COMPUTERNAME", ""),
        "user": os.environ.get("USERNAME", ""),
        "app_versions": app_versions(),
        "stores": [], "boards": [], "files": 0, "bytes": 0,
    }
    zpath = None
    try:
        # 1) 应用本地库
        stores = stores if stores is not None else find_stores()
        if not stores:
            raise RuntimeError("未检测到 Microsoft Whiteboard 本地库：请确认应用已安装并至少启动过一次")
        board_files = board_files if board_files is not None else find_board_files()
        plans = []
        for s in stores:
            if not os.path.isdir(s.get("path", "")):
                raise RuntimeError("本地库目录不存在：%s。请重新扫描后重试。" % s.get("path"))
            files = _collect_store_files(s["path"])
            if not files:
                raise RuntimeError("本地库目录中没有可备份的文件：%s" % s["path"])
            plans.append((s, files))
        total_units = sum(len(f) for _s, f in plans) + len(board_files)
        done_units = 0

        def _step(frac_span, stage, unit_total=None):
            """复制阶段占总进度的 0..0.8（有 zip 时）或 0..1。"""
            if total_units:
                _prog(0.8 * frac_span, stage, done_units, total_units)

        for s, files in plans:
            rel_base = "store/%s/%s" % (s["package"], s["name"])
            log("复制本地库 %s …" % rel_base)
            ok = 0
            for src, size, mtime in files:
                rel = rel_base + "/" + rel_posix(src, s["path"])
                dst = os.path.join(arc, rel)
                good, note = copy_any(src, dst)
                if not good:
                    raise RuntimeError("本地库文件复制失败：%s（%s）。已中止，未保留存档，本机数据未被修改"
                                       % (src, note))
                ok += 1
                manifest.append({
                    "rel": rel, "source": src, "size": size,
                    "mtime": mtime, "sha256": sha256_file(dst), "kind": "store",
                    "note": note,
                })
                done_units += 1
                _step(done_units / total_units, "copy")
            index["stores"].append({"package": s["package"], "name": s["name"],
                                    "source": s["path"], "files": ok})

        # 2) 白板文件
        for i, bf in enumerate(board_files):
            src = bf["path"]
            base = os.path.basename(src)
            rel = "boards/%s" % base
            n = 1
            while os.path.exists(os.path.join(arc, rel)):
                stem, ext = os.path.splitext(base)
                rel = "boards/%s (%d)%s" % (stem, n, ext)
                n += 1
            dst = os.path.join(arc, rel)
            good, note = copy_any(src, dst)
            if not good:
                raise RuntimeError("白板文件复制失败：%s（%s）。已中止，未保留存档" % (src, note))
            digest = sha256_file(dst)
            manifest.append({
                "rel": rel, "source": src, "size": bf.get("size", os.path.getsize(dst)),
                "mtime": bf.get("mtime", int(os.path.getmtime(dst))),
                "sha256": digest, "kind": "board", "note": note,
            })
            index["boards"].append({
                "file": base, "rel": rel, "source": src,
                "size": os.path.getsize(dst), "sha256": digest,
                "kind": "ms",
            })
            done_units += 1
            _step(done_units / total_units, "copy")
            log("收集白板文件 %s" % base)

        # 3) 写清单
        index["files"] = len(manifest)
        index["bytes"] = sum(m["size"] for m in manifest)
        with open(os.path.join(arc, MANIFEST_NAME), "w", encoding="utf-8") as f:
            json.dump({"tool": TOOL, "version": VERSION, "created": index["created"],
                       "entries": manifest}, f, ensure_ascii=False, indent=1)
        with open(os.path.join(arc, INDEX_NAME), "w", encoding="utf-8") as f:
            json.dump(index, f, ensure_ascii=False, indent=2)
        with open(os.path.join(arc, "README.txt"), "w", encoding="utf-8") as f:
            f.write(backup_readme(index))

        if make_zip:
            log("打包 zip …")
            zpath = arc + ".zip"
            zitems = []
            for dirpath, _d, filenames in os.walk(arc):
                for fn in filenames:
                    zitems.append(os.path.join(dirpath, fn))
            ztotal = len(zitems) or 1
            with zipfile.ZipFile(zpath, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
                for zi, p in enumerate(zitems, 1):
                    z.write(p, rel_posix(p, os.path.dirname(arc)))
                    _prog(0.8 + 0.2 * zi / ztotal, "zip", zi, ztotal)
            log("已生成 %s（%s）" % (zpath, human_size(os.path.getsize(zpath))))
        else:
            _prog(1.0, "done")
    except BaseException:
        if zpath and os.path.isfile(zpath):
            try:
                os.remove(zpath)
            except OSError:
                pass
        shutil.rmtree(arc, ignore_errors=True)
        raise

    # 4) 保留策略：只保留最新 keep_max 份存档（刚创建的这份受保护）
    try:
        prune_archives(out_root, keep=keep_max, log=log, protect=arc)
    except Exception as e:  # noqa: BLE001
        log("! 清理旧存档时出错（新存档不受影响）：%s" % e)
    return arc, zpath, index


def backup_readme(index):
    lines = [
        "%s 备份包" % TOOL,
        "=" * 46,
        "创建时间：%s" % index.get("created"),
        "文件数量：%s" % index.get("files"),
        "数据总量：%s" % human_size(index.get("bytes", 0)),
        "",
        "目录结构：",
        "  store/    Microsoft Whiteboard 本地库（LevelDB + 图片资产），原样复制",
        "  boards/   收集到的 .whiteboard 文件（.zclboard 不备份）",
        "  manifest.json  每个文件的来源、大小、SHA-256（校验用）",
        "  index.json     汇总信息",
        "",
        "校验：mswb verify <本目录>",
        "恢复：mswb restore <本目录> --yes",
        "",
        "注意：恢复前请完全退出 Microsoft Whiteboard（含任务栏托盘），",
        "      否则本地库文件会被占用。写入前本工具将自动备份现有数据。",
        "",
    ]
    for s in index.get("stores", []):
        lines.append("本地库：%s / %s（%d 个文件）" % (s["package"], s["name"], s["files"]))
    if index.get("boards"):
        lines.append("")
        lines.append("白板文件：")
        for b in index["boards"]:
            lines.append("  %-40s %10s  %s" % (b["file"][:40], human_size(b["size"]), b["kind"]))
    return "\n".join(lines) + "\n"


def _safe_member_path(root, rel):
    """把压缩包/清单里的相对路径解析到 root 之下；绝对路径、盘符或越界（..）返回 None。"""
    rel = str(rel or "").replace("\\", "/")
    if not rel or rel.startswith("/") or re.match(r"^[A-Za-z]:", rel):
        return None
    parts = [p for p in rel.split("/") if p not in ("", ".")]
    if not parts or any(p == ".." or ":" in p for p in parts):
        return None
    root_abs = os.path.abspath(root)
    dest = os.path.abspath(os.path.join(root_abs, *parts))
    try:
        if os.path.commonpath([root_abs, dest]) != root_abs:
            return None
    except ValueError:
        return None
    return dest


def _safe_extract_zip(z, dest):
    """逐成员解包 zip：拒绝绝对路径与 ../ 越界（zip slip）；只写成普通文件，不创建符号链接。"""
    root = os.path.abspath(dest)
    ensure_dir(root)
    infos = z.infolist()
    total = len(infos) or 1
    for idx, info in enumerate(infos, 1):
        name = info.filename
        target = _safe_member_path(root, name.rstrip("/\\"))
        if target is None:
            raise ValueError("压缩包内含非法路径：%s" % name)
        if info.is_dir() or name.endswith(("/", "\\")):
            ensure_dir(target)
            _prog(idx / total, "unzip", idx, total)
            continue
        ensure_dir(os.path.dirname(target))
        with z.open(info) as src, open(target, "wb") as out:
            shutil.copyfileobj(src, out)
        _prog(idx / total, "unzip", idx, total)


def load_archive(arc):
    """打开备份：目录或 zip。返回 (内容根目录, 临时目录或 None)。"""
    if os.path.isfile(arc) and arc.lower().endswith((".zip", ".mswbpack")):
        tmp = tempfile.mkdtemp(prefix="mswb_arc_")
        try:
            with zipfile.ZipFile(arc) as z:
                _safe_extract_zip(z, tmp)
        except Exception as e:  # noqa: BLE001
            shutil.rmtree(tmp, ignore_errors=True)
            raise ValueError("无法读取压缩包 %s（%s）" % (os.path.basename(arc), e)) from None
        for dirpath, _dirnames, filenames in os.walk(tmp):
            if MANIFEST_NAME in filenames:
                return dirpath, tmp
        shutil.rmtree(tmp, ignore_errors=True)
        raise ValueError("压缩包内缺少 manifest.json")
    if not os.path.isdir(arc):
        raise ValueError("不是备份目录或 zip：%s" % arc)
    if os.path.isfile(os.path.join(arc, MANIFEST_NAME)):
        return arc, None
    for name in sorted(os.listdir(arc), reverse=True):
        sub = os.path.join(arc, name)
        if os.path.isdir(sub) and os.path.isfile(os.path.join(sub, MANIFEST_NAME)):
            return sub, None
    raise ValueError("目录内缺少 manifest.json")


def cleanup_archive(tmp):
    if tmp:
        shutil.rmtree(tmp, ignore_errors=True)


def do_verify(arc):
    with _phase(0.0, 1.0):
        _prog(0.0, "prepare")
        with _phase(0.0, 0.25):
            root, tmp = load_archive(arc)
        try:
            with _phase(0.25, 0.30):
                try:
                    with open(os.path.join(root, MANIFEST_NAME), encoding="utf-8") as f:
                        m = json.load(f)
                except (OSError, ValueError) as e:
                    raise ValueError("存档清单 manifest.json 无法读取或已损坏（%s）" % e) from None
                entries = m.get("entries") or []
                if not isinstance(entries, list):
                    entries = []
            ok = bad = missing = 0
            problems = []
            total = 0
            n_entries = len(entries) or 1
            with _phase(0.30, 0.98):
                for idx, e in enumerate(entries, 1):
                    if not isinstance(e, dict):
                        bad += 1
                        problems.append(("条目无效", str(e)[:60]))
                        _prog(idx / n_entries, "verify", idx, n_entries)
                        continue
                    rel = e.get("rel")
                    p = _safe_member_path(root, rel)
                    sz = e.get("size", 0)
                    if isinstance(sz, int):
                        total += sz
                    if p is None:
                        bad += 1
                        problems.append(("路径非法", str(rel)))
                        _prog(idx / n_entries, "verify", idx, n_entries)
                        continue
                    if not os.path.isfile(p):
                        missing += 1
                        problems.append(("缺失", rel))
                        _prog(idx / n_entries, "verify", idx, n_entries)
                        continue
                    d = sha256_file(p)
                    if d == e.get("sha256"):
                        ok += 1
                    else:
                        bad += 1
                        problems.append(("校验不符", rel))
                    _prog(idx / n_entries, "verify", idx, n_entries)
            with _phase(0.98, 1.0):
                ip = os.path.join(root, INDEX_NAME)
                if not os.path.isfile(ip):
                    problems.append(("缺少索引", INDEX_NAME))
                else:
                    try:
                        with open(ip, encoding="utf-8") as f:
                            idxj = json.load(f)
                        if not isinstance(idxj, dict):
                            raise ValueError("不是 JSON 对象")
                    except Exception as e:  # noqa: BLE001
                        problems.append(("索引损坏", "%s（%s）" % (INDEX_NAME, e)))
                _prog(1.0, "done")
            return {"root": os.path.abspath(arc), "entries": len(entries), "ok": ok, "bad": bad,
                    "missing": missing, "bytes": total, "problems": problems,
                    "created": m.get("created")}
        finally:
            cleanup_archive(tmp)


def do_restore(arc, target=None, yes=False, force=False, progress=None, as_name=None):
    log = progress or (lambda msg: None)
    with _phase(0.0, 1.0):
        _prog(0.0, "prepare")
        with _phase(0.0, 0.12):
            root, tmp = load_archive(arc)
        try:
            return _restore_from(root, target, yes, force, log, as_name)
        finally:
            cleanup_archive(tmp)


BACKUP_TAGS = (".pre-restore-", ".bak-", ".rollback-", ".failed-")


def _store_mtime(p):
    """库目录里最新文件的修改时间，用来判断应用“现在正在用”哪一个。"""
    newest = 0.0
    try:
        for f in os.listdir(p):
            try:
                newest = max(newest, os.path.getmtime(os.path.join(p, f)))
            except OSError:
                pass
    except OSError:
        return 0.0
    return newest


def _looks_like_store(p):
    """目录像不像一个 LevelDB 本地库（有 CURRENT / MANIFEST / ldb / log / sst 之一；仅 LOCK 不算）。"""
    if not os.path.isdir(p):
        return False
    try:
        names = os.listdir(p)
    except OSError:
        return False
    for n in names:
        low = n.lower()
        # 刚建的空库可能只有 CURRENT/MANIFEST/LOG/LOCK，还没有 .ldb
        if (low.endswith((".ldb", ".log", ".sst"))
                or n.upper() == "CURRENT"
                or low.startswith("manifest")):
            return True
    return False


def resolve_store_name(base_dir, archived, log=None, forced=None, preferred=None):
    """决定写到哪个库目录：优先用应用当前实际在用的那个名字。

    重装/换机后应用可能用另一个库名（例如 DESKTOP-XXX.50 而不是备份里的
    SURFACE-159.50）。名字对不上，恢复出来的目录会被应用忽略。
    """
    if forced:
        if (not isinstance(forced, str) or any(ch in forced for ch in "/\\:")
                or forced in (".", "..")):
            raise RuntimeError("指定的库名非法：%r（只能是 LocalState 下的单级目录名）" % (forced,))
        if log:
            log("按指定库名恢复：%s" % forced)
        return forced
    if not os.path.isdir(base_dir):
        if preferred:
            if log:
                log("目标包尚无 LocalState 目录，沿用另一包的库名 %s（存档中为 %s）"
                    % (preferred, archived))
            return preferred
        return archived
    cands = []
    try:
        for n in sorted(os.listdir(base_dir)):
            p = os.path.join(base_dir, n)
            if n.lower() in ("config",):
                continue
            # 恢复时留下的备份目录也“像个库”，绝不能当成应用在用的那个
            low = n.lower()
            if any(tag in low for tag in BACKUP_TAGS):
                continue
            if not os.path.isdir(p) or not _looks_like_store(p):
                continue
            cnt = 0
            try:
                cnt = sum(1 for f in os.listdir(p) if f.lower().endswith(".ldb"))
            except OSError:
                pass
            cands.append((_store_mtime(p), cnt, n))
    except OSError:
        return archived
    if not cands:
        if preferred:
            if log:
                log("本机应用使用库名 %s，按该名称写入（存档中为 %s）"
                    % (preferred, archived))
            return preferred
        if log:
            log("应用尚未创建库目录，按存档中的名称创建：%s" % archived)
        return archived
    std = [c for c in cands if re.match(r"^SURFACE-[\d.]+$", c[2], re.I)]
    if std:
        cands = std
    cands.sort(key=lambda t: (-t[0], -t[1], t[2]))
    best = cands[0][2]
    if best != archived and log:
        log("应用当前使用 %s（存档中为 %s），按当前名称写入" % (best, archived))
    return best


def _pack_base(pkg, target=None):
    """某个应用包的 LocalState 目录。"""
    if target:
        return os.path.join(target, pkg, "LocalState")
    return os.path.join(packages_root(), pkg, "LocalState")


def _tree_size(path):
    total = 0
    for dirpath, _dirs, files in os.walk(path):
        for fn in files:
            try:
                total += os.path.getsize(os.path.join(dirpath, fn))
            except OSError:
                pass
    return total


def _check_space(need, path):
    """动手之前先看盘够不够，避免复制到一半没空间，留下半个库。"""
    try:
        free = shutil.disk_usage(path).free
    except OSError:
        return
    if need and free < need + (20 << 20):
        raise RuntimeError("磁盘空间不足：本步骤需要 %s，%s 仅剩 %s。请先释放空间。"
                           % (human_size(need), path, human_size(free)))


def _copy_tree_with_progress(src, dst, stage):
    """shutil.copytree 的带进度版本：每复制一个文件上报一次进度。"""
    total = sum(len(f) for _d, _s, f in os.walk(src)) or 1
    done = [0]

    def _cp(sp, dp, *a, **k):
        r = shutil.copy2(sp, dp, *a, **k)
        done[0] += 1
        _prog(done[0] / total, stage, done[0], total)
        return r

    shutil.copytree(src, dst, copy_function=_cp, dirs_exist_ok=True)


def safety_copy(src, log=None):
    """改动前把整个库复制到同级 <库名>.pre-restore-<时间戳>，返回备份目录。

    这是“一键回退”的原料：复制完会核对文件数，对不上就抛错中止——
    宁可不动，也不留一份不完整的底。
    """
    log = log or (lambda m: None)
    need = _tree_size(src)
    _check_space(need, os.path.dirname(src))
    stamp = now_stamp()
    dst = "%s.pre-restore-%s" % (src, stamp)
    k = 2
    while os.path.exists(dst):
        dst = "%s.pre-restore-%s-%d" % (src, stamp, k)
        k += 1
    try:
        _copy_tree_with_progress(src, dst, "savepoint")
        want = sum(len(f) for _d, _s, f in os.walk(src))
        got = sum(len(f) for _d, _s, f in os.walk(dst))
        if got != want:
            raise RuntimeError("备份不完整（%d/%d 个文件）" % (got, want))
    except BaseException as e:  # noqa: BLE001
        # 半份备份比没有更危险（看着像能回退，其实不全），直接清掉再报错
        shutil.rmtree(dst, ignore_errors=True)
        raise RuntimeError("备份失败（%s：%s）。为避免修改数据，已中止；"
                           "原库未被修改" % (type(e).__name__, e)) from None
    log("已将现有数据另存至 %s（%d 个文件，%s），可恢复"
        % (os.path.basename(dst), got, human_size(need)))
    return dst


def replace_store(src, dest, log=None):
    """整代替换：清空 dest 后把 src 的内容复制过去，返回 (文件数, 删不掉的旧文件数)。

    必须清空——新老两代 ldb/log/MANIFEST 混在一个目录里，应用会读到过期数据。
    LOCK 不复制，让应用自己建。
    """
    log = log or (lambda m: None)
    if not os.path.isdir(src):
        raise RuntimeError("源目录不存在：%s" % src)
    has_file = False
    for _dp, _dn, fns in os.walk(src):
        if any(fn.upper() != "LOCK" for fn in fns):
            has_file = True
            break
    if not has_file:
        raise RuntimeError("源目录中没有可写入的文件：%s" % src)
    _check_space(_tree_size(src), os.path.dirname(dest) or dest)
    ensure_dir(dest)
    stuck = 0
    _prog(0.0, "write")
    for n in os.listdir(dest):
        q = os.path.join(dest, n)
        try:
            if os.path.isdir(q):
                shutil.rmtree(q)
            else:
                os.remove(q)
        except OSError:
            stuck += 1
    todo = []
    for dirpath, _dirs, files in os.walk(src):
        for fn in files:
            if fn.upper() != "LOCK":
                todo.append(os.path.join(dirpath, fn))
    total = len(todo) or 1
    n_copy = 0
    try:
        for idx, sp in enumerate(todo, 1):
            dp = os.path.join(dest, os.path.relpath(sp, src))
            ensure_dir(os.path.dirname(dp))
            shutil.copy2(sp, dp)
            n_copy += 1
            _prog(idx / total, "write", idx, total)
    except BaseException as e:  # noqa: BLE001
        raise RuntimeError("写入中途失败（%s：%s）。目标库当前不完整，"
                           "请在工具中执行「⑤ 恢复历史版本」恢复至操作前的备份"
                           "（命令行：mswb rollback --yes）" % (type(e).__name__, e)) from None
    return n_copy, stuck


def _stamp_ts(stamp):
    """把 20261213-180301 这种备份时间戳换成秒；解析不了给 0。"""
    try:
        return int(time.mktime(time.strptime(stamp[:15], "%Y%m%d-%H%M%S")))
    except (ValueError, OverflowError):
        return 0


def list_rollbacks(target=None):
    """列出“改动前自动备份”的时间点，按时间从新到旧。

    一次操作会给主包和优化包各留一份，两者时间戳通常相同（偶尔差一两秒），
    按时间戳合并成一个时间点看。合并条件：标签相同（自动备份 / 手动还原点）、
    时间相差不超过 3 秒、同一个包不重复。不同操作的时间戳即使重合也不会混在一起。
    """
    base = target or packages_root()
    found = []
    if not base or not os.path.isdir(base):
        return []
    for pkg in sorted(os.listdir(base)):
        if not pkg.lower().startswith("microsoft.whiteboard"):
            continue
        ls = os.path.join(base, pkg, "LocalState")
        if not os.path.isdir(ls):
            continue
        try:
            names = os.listdir(ls)
        except OSError:
            continue
        for n in names:
            low = n.lower()
            tag = next((t for t in BACKUP_TAGS if t in low), None)
            if not tag:
                continue
            p = os.path.join(ls, n)
            if not os.path.isdir(p) or not _looks_like_store(p):
                continue
            store_name, stamp = n.split(tag, 1)
            found.append({"package": pkg, "name": store_name, "stamp": stamp,
                          "tag": tag, "ts": _stamp_ts(stamp), "path": p,
                          "manual": tag == ".rollback-",
                          "files": sum(len(f) for _d, _s, f in os.walk(p)),
                          "bytes": _tree_size(p)})
    found.sort(key=lambda x: (x["ts"], x["package"]))
    groups = []
    for it in found:
        hit = None
        for g in groups:
            if (g["tag"] == it["tag"] and abs(it["ts"] - g["ts"]) <= 3
                    and not any(x["package"] == it["package"] for x in g["items"])):
                hit = g
                break
        if hit is not None:
            hit["items"].append(it)
            hit["files"] += it["files"]
            hit["bytes"] += it["bytes"]
            hit["manual"] = hit["manual"] or it["manual"]
        else:
            groups.append({"ts": it["ts"], "stamp": it["stamp"], "tag": it["tag"],
                           "when": time.strftime("%Y-%m-%d %H:%M:%S",
                                                 time.localtime(it["ts"])),
                           "manual": it["manual"],
                           "items": [it], "files": it["files"], "bytes": it["bytes"]})
    groups.sort(key=lambda g: (-g["ts"], g["tag"]))
    return groups


def pick_rollback(stamp=None, target=None):
    """按时间点挑一组回退原料；不给就取最近一组。"""
    groups = list_rollbacks(target)
    if not groups:
        raise RuntimeError("无可用的历史版本（备份仅在写入前自动创建，"
                           "本机暂无此类记录）")
    if not stamp:
        return groups[0]
    digits = "".join(ch for ch in stamp if ch.isdigit())
    for g in groups:
        if digits and "".join(ch for ch in g["stamp"] if ch.isdigit()).startswith(digits):
            return g
    raise RuntimeError("未找到匹配的时间点 %s；可用时间点：%s"
                       % (stamp, "、".join(g["stamp"] for g in groups[:8])))


def do_rollback(group=None, target=None, yes=False, force=False, progress=None,
                stamp=None):
    """把白板恢复至某次写入前的自动备份（或手动还原点）。

    恢复本身也会先备份，所以可以再恢复至更早的时间点。
    """
    with _phase(0.0, 1.0):
        _prog(0.0, "prepare")
        return _do_rollback_impl(group, target, yes, force, progress, stamp)


def _do_rollback_impl(group=None, target=None, yes=False, force=False, progress=None,
                      stamp=None):
    log = progress or (lambda m: None)
    if group is None or isinstance(group, str):
        group = pick_rollback(group or stamp, target)
    if not yes:
        raise RuntimeError("恢复将覆盖当前本地库，需 --yes 确认")

    # 本机某个包的 LocalState 已有正在使用的库名时，另一个包缺库目录则沿用同一名称
    machine_name = None
    for it in group["items"]:
        base_dir = _pack_base(it["package"], target)
        if os.path.isdir(base_dir):
            probe = resolve_store_name(base_dir, it["name"], None, None)
            if probe != it["name"]:
                machine_name = probe
                break

    # 预检：源目录存在且有数据、全部目标库未被占用。任何一项不通过都在修改数据之前中止
    plan = []
    for it in group["items"]:
        if not os.path.isdir(it["path"]):
            raise RuntimeError("备份目录不存在：%s，已中止；本机数据未被修改" % it["path"])
        has_file = False
        for _dp, _dn, fns in os.walk(it["path"]):
            if any(fn.upper() != "LOCK" for fn in fns):
                has_file = True
                break
        if not has_file:
            raise RuntimeError("备份目录为空或不完整：%s，已中止；本机数据未被修改" % it["path"])
        base_dir = _pack_base(it["package"], target)
        dest = os.path.join(base_dir, resolve_store_name(base_dir, it["name"], log, None,
                                                         preferred=machine_name))
        lock = os.path.join(dest, "LOCK")
        if os.path.isfile(lock) and not force:
            try:
                with open(lock, "r+b"):
                    pass
            except Exception:  # noqa: BLE001
                raise RuntimeError("本地库正在被白板应用使用（LOCK 被占用）：%s。"
                                   "请先完全退出 Microsoft Whiteboard。" % dest)
        plan.append((it, base_dir, dest))
    results = []
    nplan = len(plan) or 1
    for pi, (it, base_dir, dest) in enumerate(plan):
        with _phase(pi / nplan, (pi + 1) / nplan):
            ensure_dir(base_dir)
            log("恢复至 %s：%s" % (it["stamp"], dest))
            with _phase(0.0, 0.25):
                if os.path.isdir(dest) and _looks_like_store(dest):
                    safety_copy(dest, log)
                else:
                    _prog(0.25, "savepoint")
            with _phase(0.25, 0.70):
                n, stuck = replace_store(it["path"], dest, log)
            if stuck:
                log("! 有 %d 个旧文件无法删除（应用可能仍在运行）" % stuck)
            checks = []
            for dirpath, _dirs, files in os.walk(it["path"]):
                for fn in files:
                    if fn.upper() == "LOCK":
                        continue
                    sp = os.path.join(dirpath, fn)
                    dp = os.path.join(dest, os.path.relpath(sp, it["path"]))
                    checks.append((sp, dp))
            want = bad = 0
            nchk = len(checks) or 1
            with _phase(0.70, 1.0):
                for ci, (sp, dp) in enumerate(checks, 1):
                    want += 1
                    try:
                        if sha256_file(sp) != sha256_file(dp):
                            bad += 1
                    except OSError:
                        bad += 1
                    _prog(ci / nchk, "recheck", ci, nchk)
            results.append({"store": it["name"], "dest": dest, "files": n,
                            "checked": want, "bad": bad, "stamp": it["stamp"]})
            log("已写入 %d 个文件，复核 %d/%d 一致" % (n, want - bad, want))
    return results


def _make_rollback_point_one(base, pkg, log):
    """为单个应用包创建一个还原点；不需要或失败时返回 None 或抛出 RuntimeError。"""
    ls = os.path.join(base, pkg, "LocalState")
    if not os.path.isdir(ls):
        return None
    cands = []
    for n in os.listdir(ls):
        p = os.path.join(ls, n)
        if not os.path.isdir(p) or not _looks_like_store(p):
            continue
        if any(t in n.lower() for t in BACKUP_TAGS):
            continue
        try:
            cnt = sum(1 for f in os.listdir(p) if f.lower().endswith(".ldb"))
            cands.append((_store_mtime(p), cnt, n, p))
        except OSError:
            pass
    if not cands:
        return None
    std = [c for c in cands if re.match(r"^SURFACE-[\d.]+$", c[2], re.I)]
    if std:
        cands = std
    cands.sort()
    src = cands[-1][3]
    need = _tree_size(src)
    _check_space(need, os.path.dirname(src))
    stamp = now_stamp()
    dst = "%s.rollback-%s" % (src, stamp)
    k = 2
    while os.path.exists(dst):
        dst = "%s.rollback-%s-%d" % (src, stamp, k)
        k += 1
    try:
        _copy_tree_with_progress(src, dst, "savepoint")
        want = sum(len(f) for _d, _s, f in os.walk(src))
        got = sum(len(f) for _d, _s, f in os.walk(dst))
        if got != want:
            raise RuntimeError("还原点不完整（%d/%d 个文件）" % (got, want))
    except BaseException as e:  # noqa: BLE001
        shutil.rmtree(dst, ignore_errors=True)
        if isinstance(e, RuntimeError):
            raise
        raise RuntimeError("创建还原点失败（%s：%s），已清理本次未完成的目录；原库未被修改"
                           % (type(e).__name__, e)) from None
    log("还原点 %s（%d 个文件，%s）"
        % (os.path.basename(dst), got, human_size(need)))
    return {"package": pkg, "store": os.path.basename(src), "path": dst,
            "files": got, "bytes": need, "stamp": stamp}


def create_rollback_point(target=None, progress=None):
    """手动创建还原点：把应用正在用的库整份复制成 <库名>.rollback-<时间戳>。

    与自动备份放在一起，在「⑤ 恢复历史版本」中可见、可选。
    选择库目录时以库内最新文件的修改时间为准（目录本身的修改时间不随文件写入变化），
    且与还原时一致：有标准 SURFACE-* 库时只看标准库。
    """
    log = progress or (lambda m: None)
    base = target or packages_root()
    if not base or not os.path.isdir(base):
        raise RuntimeError("找不到白板数据目录：%s" % (base or "（空）"))
    with _phase(0.0, 1.0):
        _prog(0.0, "prepare")
        made = []
        pkgs = [p for p in sorted(os.listdir(base))
                if p.lower().startswith("microsoft.whiteboard")]
        total = len(pkgs) or 1
        for pi, pkg in enumerate(pkgs, 1):
            with _phase((pi - 1) / total, pi / total):
                try:
                    rec = _make_rollback_point_one(base, pkg, log)
                except BaseException:
                    for _m in made:
                        # 本次已为其它包建好的还原点也一并清除，避免只剩半个还原点组
                        shutil.rmtree(_m["path"], ignore_errors=True)
                    raise
                if rec:
                    made.append(rec)
        if not made:
            raise RuntimeError("未找到可创建还原点的白板数据（请确认 Microsoft Whiteboard 已在本机启动过）")
        return made


def _restore_from(root, target, yes, force, log, as_name=None):
    try:
        with open(os.path.join(root, INDEX_NAME), encoding="utf-8") as f:
            index = json.load(f)
    except OSError as e:
        raise RuntimeError("存档缺少 index.json 或无法读取（%s），已中止；本机数据未被修改" % e) from None
    except ValueError as e:
        raise RuntimeError("存档的 index.json 无法解析（%s），已中止；本机数据未被修改" % e) from None
    if not isinstance(index, dict):
        raise RuntimeError("存档的 index.json 格式不正确，已中止；本机数据未被修改")
    stores = index.get("stores") or []
    if not stores:
        raise ValueError("这个备份里没有本地库（只有白板文件），无需恢复")
    if not yes:
        raise RuntimeError("恢复会覆盖现有本地库，需要 --yes 确认")
    _prog(0.0, "prepare")

    entries = []
    mpath = os.path.join(root, MANIFEST_NAME)
    if os.path.isfile(mpath):
        try:
            with open(mpath, encoding="utf-8") as f:
                mj = json.load(f)
            entries = (mj.get("entries") or []) if isinstance(mj, dict) else []
        except (OSError, ValueError):
            entries = []

    def _base_of(pkg):
        if target:
            return os.path.join(target, pkg, "LocalState")
        return os.path.join(packages_root(), pkg, "LocalState")

    def _is_std(n):
        return bool(re.match(r"^SURFACE-[\d.]+$", n, re.I))

    # 存档来自哪个版本？跟本机不一致就提醒一句（跨版本恢复多半能用，但风险不同）
    arc_vers = {v.get("version") for v in (index.get("app_versions") or []) if v.get("version")}
    now_vers = {v["version"] for v in app_versions() if v["version"]}
    if arc_vers and now_vers and not (arc_vers & now_vers):
        log("! 存档来自白板 %s，本机为 %s：版本不同，应用可能对旧库执行格式升级；"
            "建议先执行 ① 保存存档，再还原"
            % ("/".join(sorted(arc_vers)), "/".join(sorted(now_vers))))

    # 先看这台机器上白板当前用的是哪个库名（可能是 DESKTOP-XXX.50），
    # 两个应用的包（主包 / Optimized）要写成同一个名字，否则其中一个会被忽略。
    machine_name = None
    for s in stores:
        b = _base_of(s["package"])
        if not as_name and os.path.isdir(b):
            probe = resolve_store_name(b, s["name"], None, None)
            if probe != s["name"]:
                machine_name = probe
                break

    # 预检（任何一项不通过都在修改数据之前中止，本机数据保持原样）：
    #   1) 存档里每个库目录存在，且文件与清单逐字节一致（缺失 / 多出 / SHA-256 不符均中止）；
    #   2) 同一应用包的多个存档目录不会写到同一个目标库（只保留其中最匹配的一个）；
    #   3) 所有目标库都未被白板应用占用。
    resolved = []
    for si, s in enumerate(stores):
        if not isinstance(s, dict):
            raise RuntimeError("存档索引损坏：stores 条目格式无效，已中止；本机数据未被修改")
        pkg, sname = s.get("package"), s.get("name")
        if (not pkg or not sname
                or any(ch in str(pkg) + str(sname) for ch in "/\\:")
                or pkg in (".", "..") or sname in (".", "..")):
            raise RuntimeError("存档索引损坏：stores 条目缺少 package/name 或名称非法，已中止；本机数据未被修改")
        src_base = os.path.join(root, "store", pkg, sname)
        if not os.path.isdir(src_base):
            raise RuntimeError("存档不完整：缺少本地库目录 store/%s/%s，已中止；本机数据未被修改"
                               % (pkg, sname))
        prefix = "store/%s/%s/" % (pkg, sname)
        want = {}
        for e in entries:
            if not isinstance(e, dict):
                continue
            rel = e.get("rel") or ""
            if e.get("kind") != "store" or not isinstance(rel, str) or not rel.startswith(prefix):
                continue
            sub_rel = rel[len(prefix):]
            if not sub_rel or os.path.basename(sub_rel).upper() == "LOCK":
                continue
            if (sub_rel.startswith("/") or "\\" in sub_rel or ":" in sub_rel
                    or any(part in ("", ".", "..") for part in sub_rel.split("/"))):
                raise RuntimeError("存档清单包含非法路径：%s，已中止；本机数据未被修改" % rel)
            want[sub_rel] = e.get("sha256")
        if not want:
            raise RuntimeError("存档不完整：清单中没有 store/%s/%s 的文件记录，已中止；本机数据未被修改"
                               % (pkg, sname))
        actual = {}
        for dp, _dn, fns in os.walk(src_base):
            for fn in fns:
                if fn.upper() == "LOCK":
                    continue
                p = os.path.join(dp, fn)
                actual[os.path.relpath(p, src_base).replace("\\", "/")] = p
        missing = sorted(rel for rel in want if rel not in actual)
        extra = sorted(rel for rel in actual if rel not in want)
        if missing:
            raise RuntimeError("存档不完整：清单列出的 %d 个文件在存档中缺失（如 %s），已中止；本机数据未被修改"
                               % (len(missing), missing[0]))
        if extra:
            raise RuntimeError("存档内容与清单不一致：存在清单外的 %d 个文件（如 %s），已中止；本机数据未被修改"
                               % (len(extra), extra[0]))
        for vi, (rel, want_sha) in enumerate(want.items(), 1):
            try:
                got = sha256_file(actual[rel])
            except OSError as e:
                raise RuntimeError("存档文件无法读取：%s（%s），已中止；本机数据未被修改"
                                   % (rel, e)) from None
            if not want_sha or got != want_sha:
                raise RuntimeError("存档校验失败：%s 的 SHA-256 与清单不符，已中止；本机数据未被修改"
                                   % rel)
            _prog(0.35 * ((si + vi / len(want)) / max(len(stores), 1)), "verify",
                  vi, len(want))
        base_dir = _base_of(pkg)
        name = resolve_store_name(base_dir, sname, log, as_name, preferred=machine_name)
        resolved.append((s, src_base, os.path.join(base_dir, name)))

    plan = []
    seen = {}
    for item in resolved:
        s, _src, dest_base = item
        key = os.path.normcase(os.path.abspath(dest_base))
        if key in seen:
            cur = plan[seen[key]]

            def _rank(it):
                nm = it[0]["name"]
                return (1 if nm.lower() == os.path.basename(dest_base).lower() else 0,
                        1 if _is_std(nm) else 0)

            r_new, r_cur = _rank(item), _rank(cur)
            if r_new == r_cur:
                raise RuntimeError(
                    "存档中同一应用包存在多个本地库目录（%s、%s），无法确定恢复到哪一个，已中止；本机数据未被修改"
                    % (cur[0]["name"], s["name"]))
            if r_new > r_cur:
                log("! 同一应用包存在多个本地库目录，目标库 %s 只恢复 %s（忽略 %s）"
                    % (dest_base, s["name"], cur[0]["name"]))
                plan[seen[key]] = item
            else:
                log("! 同一应用包存在多个本地库目录，目标库 %s 只恢复 %s（忽略 %s）"
                    % (dest_base, cur[0]["name"], s["name"]))
            continue
        seen[key] = len(plan)
        plan.append(item)

    for s, src_base, dest_base in plan:
        lock = os.path.join(dest_base, "LOCK")
        busy = False
        if os.path.isfile(lock):
            try:
                with open(lock, "r+b"):
                    pass
            except Exception:
                busy = True
        if busy and not force:
            raise RuntimeError("本地库正在被白板应用使用（LOCK 被占用）：%s。"
                               "请先完全退出 Microsoft Whiteboard，或加 --force 强制继续。"
                               % dest_base)

    results = []
    nplan = len(plan) or 1
    for pi, (s, src_base, dest_base) in enumerate(plan):
        with _phase(0.35 + 0.65 * pi / nplan, 0.35 + 0.65 * (pi + 1) / nplan):
            log("恢复 %s → %s" % (s["name"], dest_base))
            with _phase(0.0, 0.22):
                if os.path.isdir(dest_base):
                    safety_copy(dest_base, log)
                else:
                    _prog(1.0, "savepoint")
            with _phase(0.22, 0.62):
                ensure_dir(dest_base)
                n, stuck = replace_store(src_base, dest_base, log)
            if stuck:
                log("! 有 %d 个旧文件无法删除（应用可能仍在运行），已继续写入" % stuck)
            else:
                log("已清空目标库旧文件，整库替换")
            results.append({"store": s["name"], "dest": dest_base, "files": n})
            log("已恢复 %d 个文件" % n)

            # 落盘后按 manifest 的 SHA-256 复核一遍：换到别的电脑时，
            # 这行“复核 N/N 一致”才是“数据真的完整搬过去了”的证据。
            prefix = "store/%s/%s/" % (s["package"], s["name"])
            want = {e["rel"][len(prefix):]: e.get("sha256")
                    for e in entries
                    if isinstance(e, dict) and e.get("kind") == "store"
                    and isinstance(e.get("rel"), str) and e.get("rel", "").startswith(prefix)
                    and os.path.basename(e.get("rel", "")).upper() != "LOCK"}
            bad = []
            nwant = len(want) or 1
            with _phase(0.62, 1.0):
                for wi, (rel, want_sha) in enumerate(want.items(), 1):
                    try:
                        if not want_sha or sha256_file(os.path.join(dest_base, rel)) != want_sha:
                            bad.append(rel)
                    except OSError:
                        bad.append(rel)
                    _prog(wi / nwant, "recheck", wi, nwant)
            results[-1]["checked"] = len(want)
            results[-1]["bad"] = len(bad)
            if not want:
                log("存档里没有这个库的文件清单，跳过复核")
            elif bad:
                log("! 复核发现 %d/%d 个文件与存档不一致" % (len(bad), len(want)))
                for rel in bad[:5]:
                    log("    - %s" % rel)
            else:
                log("复核：%d/%d 个文件与存档逐字节一致" % (len(want), len(want)))
    return results


# =============================================================================
# 5c. 重扫存档目录、重建清单（修复用，命令行未暴露）
# =============================================================================
def rebuild_archive_index(arc, log=None):
    """重新扫一遍存档目录，重建 manifest.json / index.json。

    用于清单损坏时的修复：按磁盘上的实际文件重算大小与 SHA-256。
    """
    log = log or (lambda m: None)
    entries, stores, boards = [], {}, []
    total = 0
    for dirpath, _dirs, filenames in os.walk(arc):
        for fn in sorted(filenames):
            p = os.path.join(dirpath, fn)
            rel = rel_posix(p, arc)
            if rel in (MANIFEST_NAME, INDEX_NAME):
                continue
            size = os.path.getsize(p)
            total += size
            if rel.startswith("store/"):
                kind = "store"
                parts = rel.split("/")
                if len(parts) >= 4:
                    key = (parts[1], parts[2])
                    stores.setdefault(key, []).append(rel)
            elif rel.startswith("boards/"):
                kind = "board"
                boards.append(rel)
            else:
                kind = "other"
            entries.append({"rel": rel, "source": "", "size": size,
                            "mtime": int(os.path.getmtime(p)),
                            "sha256": sha256_file(p), "kind": kind, "note": ""})
    index = {
        "tool": TOOL, "version": VERSION, "kind": "mswb-backup",
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "machine": os.environ.get("COMPUTERNAME", ""),
        "user": os.environ.get("USERNAME", ""),
        "stores": [], "boards": [], "files": len(entries), "bytes": total,
    }
    for (pkg, name), rels in sorted(stores.items()):
        index["stores"].append({"package": pkg, "name": name,
                                "source": "(重建)", "files": len(rels)})
    for rel in boards:
        p = os.path.join(arc, rel)
        index["boards"].append({"file": os.path.basename(rel), "rel": rel,
                                "source": "(重建)", "size": os.path.getsize(p),
                                "sha256": sha256_file(p), "kind": "ms"})
    with open(os.path.join(arc, MANIFEST_NAME), "w", encoding="utf-8") as f:
        json.dump({"tool": TOOL, "version": VERSION,
                   "created": index["created"], "entries": entries},
                  f, ensure_ascii=False, indent=1)
    with open(os.path.join(arc, INDEX_NAME), "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)
    log("清单重建：%d 个文件，%s" % (len(entries), human_size(total)))
    return index


# 存档融合（2.3.0 曾因找不到“板列表”而移除；2.6.0 已重新实现，见文件前部第 5b 节与
# merge_store / do_merge / apply_merged_store，命令行：mswb merge）。


# =============================================================================
# 6. 本地库解析导出
# =============================================================================
def do_dump(store_dir, out_dir=None, progress=None, extract_assets=True,
            max_texts=5000):
    with _phase(0.0, 1.0):
        _prog(0.0, "prepare")
        return _do_dump_impl(store_dir, out_dir, progress, extract_assets, max_texts)


def _do_dump_impl(store_dir, out_dir=None, progress=None, extract_assets=True,
                  max_texts=5000):
    log = progress or (lambda msg: None)
    if not store_dir:
        found = find_stores()
        store_dir = found[0]["path"] if found else None
    if not store_dir or not os.path.isdir(store_dir):
        raise ValueError("找不到本地库目录")
    out_dir = out_dir or os.path.join(default_out_dir(), "本地库导出-" + now_stamp())
    ensure_dir(out_dir)
    log("读取 LevelDB：%s" % store_dir)
    with _phase(0.0, 0.35):
        kv = read_leveldb(store_dir)
    log("读到 %d 个键" % len(kv))

    # 1) 键值
    kvpath = os.path.join(out_dir, "kv.jsonl.gz")
    nkv = len(kv) or 1
    with gzip.open(kvpath, "wt", encoding="utf-8") as f:
        for ki, k in enumerate(sorted(kv), 1):
            v = kv[k]
            f.write(json.dumps({
                "key_hex": k.hex(),
                "key_u64": int.from_bytes(k, "little") if len(k) == 8 else None,
                "key_text": k.decode("utf-8", "replace") if _looks_text(k) else None,
                "size": len(v),
                "sha256": hashlib.sha256(v).hexdigest()[:16],
                "value_b64": base64.b64encode(v).decode() if len(v) <= 4096 else None,
                "value_preview": (v[:64].hex() + ("..." if len(v) > 64 else ""))
                                 if len(v) > 4096 else None,
            }, ensure_ascii=False) + "\n")
            _prog(0.35 + 0.30 * ki / nkv, "dump", ki, nkv)

    # 2) 资产
    assets = 0
    with _phase(0.65, 0.75):
        if extract_assets:
            adir = ensure_dir(os.path.join(out_dir, "assets"))
            names = [fn for fn in sorted(os.listdir(store_dir))
                     if os.path.isfile(os.path.join(store_dir, fn))
                     and fn.upper() not in ("LOCK", "LOG", "CURRENT", "LOG.OLD")
                     and not fn.lower().endswith((".ldb", ".log", ".sst"))
                     and not fn.lower().startswith("manifest")]
            nnames = len(names) or 1
            for ai, fn in enumerate(names, 1):
                p = os.path.join(store_dir, fn)
                _prog(ai / nnames, "dump", ai, nnames)
                try:
                    with open(p, "rb") as fh:
                        head = fh.read(8)
                except Exception:
                    continue
                if head.startswith(b"\x89PNG"):
                    shutil.copy2(p, os.path.join(adir, fn + ".png"))
                    assets += 1
                elif head.startswith(b"\xff\xd8\xff"):
                    shutil.copy2(p, os.path.join(adir, fn + ".jpg"))
                    assets += 1
                elif head.startswith(b"GIF8"):
                    shutil.copy2(p, os.path.join(adir, fn + ".gif"))
                    assets += 1
        else:
            _prog(1.0, "dump")

    # 3) 文本抢救
    texts, seen = [], set()
    items = list(kv.items())
    mitems = len(items) or 1
    with _phase(0.75, 0.90):
        for mi, (k, v) in enumerate(items, 1):
            if mi % 200 == 0 or mi == mitems:
                _prog(mi / mitems, "dump", mi, mitems)
            if len(v) < 4:
                continue
            for s in extract_strings(v):
                s = s.strip()
                if len(s) < 4 or s in seen:
                    continue
                seen.add(s)
                texts.append(s)
                if len(texts) >= max_texts:
                    break
            if len(texts) >= max_texts:
                break
    tpath = os.path.join(out_dir, "texts.txt")
    with open(tpath, "w", encoding="utf-8") as f:
        f.write("\n".join(texts))

    # 4) 富文本（最像白板真实文字的部分）
    rich, rseen = [], set()
    with _phase(0.90, 1.0):
        rich_src = [v for k, v in items if len(v) > 16]
        mrich = len(rich_src) or 1
        for ri, v in enumerate(rich_src, 1):
            if ri % 500 == 0 or ri == mrich:
                _prog(ri / mrich, "dump", ri, mrich)
            for t in extract_richtext([v]):
                if t in rseen:
                    continue
                rseen.add(t)
                rich.append(t)
                if len(rich) >= max_texts:
                    break
            if len(rich) >= max_texts:
                break
    with open(os.path.join(out_dir, "richtext.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(rich))

    stats = {
        "store": store_dir,
        "keys": len(kv),
        "bytes": sum(len(v) for v in kv.values()),
        "assets": assets,
        "texts": len(texts),
        "richtext": len(rich),
        "largest": sorted(((len(v), k.hex()) for k, v in kv.items()), reverse=True)[:20],
        "exported_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "out": out_dir,
    }
    with open(os.path.join(out_dir, "stats.json"), "w", encoding="utf-8") as f:
        json.dump(stats, f, ensure_ascii=False, indent=2)
    log("导出完成：%s（%d 键 / %d 文本 / %d 资产）" % (out_dir, len(kv), len(texts), assets))
    return stats


def _looks_text(b):
    if not b:
        return False
    try:
        s = b.decode("utf-8")
    except Exception:
        return False
    return all(32 <= ord(c) < 127 or ord(c) > 127 for c in s) and s.isprintable()


# =============================================================================
# 7. 命令实现
# =============================================================================
def cmd_scan(args):
    stores = find_stores()
    files = find_board_files()
    print("=" * 68)
    print("%s v%s　本机扫描" % (TOOL, VERSION))
    print("=" * 68)
    print("\n【微软白板本地库】")
    if not stores:
        print("  未找到。可能没安装 Microsoft Whiteboard，或从未打开过。")
    for s in stores:
        print("  · %-46s %8s  %d 个 .ldb  %s"
              % (s["package"] + "\\" + s["name"], human_size(s["bytes"]),
                 s["ldb_count"], s["path"]))
    print("\n【白板存档文件】")
    if not files:
        print("  未找到 .whiteboard 文件")
    for f in files:
        try:
            r = classify_board_file(f["path"])
            tag = {"native": "原生", "synthetic": "合成", "container-only": "空壳",
                   "corrupt": "损坏", "not-fluid": "非容器"}.get(r["verdict"], "?")
        except Exception:
            tag = "?"
        print("  · %-4s %10s  %s" % (tag, human_size(f["size"]), f["path"]))
    if FOREIGN_SKIPPED["count"]:
        print("  （另有 %d 个 .zclboard 已跳过：属于另一款白板，不在本工具范围）"
              % FOREIGN_SKIPPED["count"])
    print("\n合计：%d 个本地库，%d 个白板文件" % (len(stores), len(files)))
    return 0


def cmd_backup(args):
    keep = getattr(args, "keep", None)
    arc, z, index = do_backup(out_root=args.out, make_zip=not args.no_zip,
                              progress=lambda m: print("· " + m), keep_max=keep)
    print("\n备份完成")
    print("  目录：%s" % arc)
    if z:
        print("  压缩：%s" % z)
    print("  文件：%d 个，共 %s" % (index["files"], human_size(index["bytes"])))
    print("  白板：%d 个存档文件" % len(index["boards"]))
    return 0


def cmd_autobackup(args):
    """定时任务与命令行共用的自动备份入口：备份 + 按保留数量清理旧存档。"""
    keep = getattr(args, "keep", None)
    try:
        r = run_auto_backup(progress=lambda m: print("· " + m), keep=keep)
    except Exception as e:  # noqa: BLE001
        print("自动备份失败：%s" % e)
        return 1
    print("自动备份完成：%s" % r["arc"])
    print("  文件：%d 个，共 %s；保留上限：%s"
          % (r["files"], human_size(r["bytes"]),
             r["keep_max"] if int(r["keep_max"] or 0) > 0 else "不限制"))
    return 0


def cmd_verify(args):
    r = do_verify(args.archive)
    print("备份：%s" % r["root"])
    print("创建：%s" % r["created"])
    print("条目：%d 个，共 %s" % (r["entries"], human_size(r["bytes"])))
    print("完好：%d　不符：%d　缺失：%d" % (r["ok"], r["bad"], r["missing"]))
    for kind, rel in r["problems"][:40]:
        print("  ! %s：%s" % (kind, rel))
    print("\n结论：%s" % ("存档完整，校验通过" if not r["problems"] else "存档存在问题，详见上文"))
    return 0 if not r["problems"] else 2


def cmd_list(args):
    root, tmp = load_archive(args.archive)
    try:
        with open(os.path.join(root, INDEX_NAME), encoding="utf-8") as f:
            idx = json.load(f)
    finally:
        cleanup_archive(tmp)
    print("备份：%s（%s）" % (os.path.abspath(args.archive), idx.get("created")))
    print("机器：%s　用户：%s" % (idx.get("machine"), idx.get("user")))
    print("\n本地库：")
    for s in idx.get("stores", []):
        print("  · %s / %s（%d 个文件）" % (s["package"], s["name"], s["files"]))
    print("\n白板文件：")
    for b in idx.get("boards", []):
        print("  · %-8s %10s  %s" % (b["kind"].upper(), human_size(b["size"]), b["file"]))
    print("\n共 %d 个文件，%s" % (idx.get("files", 0), human_size(idx.get("bytes", 0))))
    return 0


def cmd_restore(args):
    res = do_restore(args.archive, target=args.to, yes=args.yes,
                     force=args.force, progress=lambda m: print("· " + m),
                     as_name=getattr(args, "as_name", None))
    print("\n恢复完成")
    bad_total = 0
    for r in res:
        print("  · %s → %s（%d 个文件，复核 %d 一致 / %d 不符）"
              % (r["store"], r["dest"], r["files"],
                 r.get("checked", 0) - r.get("bad", 0), r.get("bad", 0)))
        bad_total += r.get("bad", 0)
    print("若白板应用仍显示旧内容，请完全退出后重开。")
    return 1 if bad_total else 0


def cmd_merge(args):
    print("%s v%s — 存档融合" % (TOOL, VERSION))
    res = do_merge(args.base, args.extra, out=args.out, log=lambda m: print("· " + m))
    print("\n融合完成：")
    print("  输出库：%s" % res["out"])
    print("  键数：底库 %d + 待并入 %d → 输出 %d（新写入 %d 个键）"
          % (res["keys_base"], res["keys_extra"], res["keys_out"], res["puts"]))
    print("  改号对象：%d 个；图库卡片：%d 张；记录链节点：%d 个"
          % (res["remapped"], res["cards"], len(res["records"])))
    if res.get("skipped_row") is not None:
        print("  待并入库的链首行与底库行节点同源（同一张卡的旧版本），已保留底库版本、不重复建卡：%x"
              % res["skipped_row"])
    if res.get("edges_skipped"):
        print("  并入待并入库独有的库级边 %d 条（与底库同键的边以底库为准）"
              % res["edges_skipped"])
    if res.get("edge_conflicts"):
        print("  （同键边冲突 %d 条，保留底库版本）" % res["edge_conflicts"])
    if args.apply:
        if not args.yes:
            print("\n未加 --yes，未写入本机白板。输出库在：%s" % res["out"])
            return 1
        r = apply_merged_store(res["out"], target=args.to, yes=True, force=args.force,
                               log=lambda m: print("· " + m))
        print("\n已写入本机白板：%s（%d 个文件）" % (r["dest"], r["files"]))
        print("请完全退出并重新打开白板，图库应同时列出融合后的全部白板。")
    else:
        print("\n输出库已就绪：%s" % res["out"])
        print("确认白板已退出后，可加 --apply --yes 写入本机（会先自动备份当前库），")
        print("或把该目录整个复制到 LocalState\\SURFACE-159.50 下。")
    return 0


def cmd_mark(args):
    made = create_rollback_point(target=args.to, progress=lambda m: print("· " + m))
    print("\n还原点已创建：")
    for m in made:
        print("  · %s" % m["path"])
        print("    %d 个文件，%s" % (m["files"], human_size(m["bytes"])))
    print("\n恢复至该状态：先执行 rollback --list 查看时间点，再执行 rollback %s --yes"
          % made[0]["stamp"])
    return 0


def cmd_rollback(args):
    if args.list:
        gs = list_rollbacks(args.to)
        if not gs:
            print("本机暂无可恢复的历史版本。")
            print("（备份仅在写入操作前自动创建：还原、导入均会创建。）")
            return 0
        print("可恢复的历史版本（按时间倒序）：")
        for i, g in enumerate(gs):
            print("  [%d] %s%s   %d 个库  %d 个文件  %s"
                  % (i, g["when"], "（手动还原点）" if g.get("manual") else "",
                     len(g["items"]), g["files"], human_size(g["bytes"])))
            for it in g["items"]:
                print("        %s" % it["path"])
        return 0
    if not args.yes:
        print("恢复将覆盖当前本地库。确认请追加 --yes。\n可使用 rollback --list 查看可用时间点。")
        return 2
    res = do_rollback(stamp=args.stamp, target=args.to, yes=True,
                      force=args.force, progress=lambda m: print("· " + m))
    print("\n恢复完成")
    bad = 0
    for r in res:
        print("  · %s → %s" % (r["store"], r["dest"]))
        print("    %d 个文件，复核 %d 一致 / %d 不符"
              % (r["files"], r["checked"] - r["bad"], r["bad"]))
        bad += r["bad"]
    print("\n请启动 Microsoft Whiteboard 确认结果。如需其他版本，可恢复至更早的时间点（恢复前亦自动备份）。")
    return 1 if bad else 0


def cmd_dump(args):
    st = do_dump(args.store, args.out, progress=lambda m: print("· " + m))
    print("\n导出目录：%s" % st["out"])
    print("  键值：kv.jsonl.gz（%d 个键，%s）" % (st["keys"], human_size(st["bytes"])))
    print("  文本：texts.txt（%d 条）" % st["texts"])
    print("  资产：assets/（%d 个）" % st["assets"])
    return 0


def cmd_doctor(args):
    r = doctor(progress=lambda m: print("· " + m))
    print("\n应用包：")
    if r["versions"]:
        for v in r["versions"]:
            mark = "（已验证）" if v["version"] in r.get("tested_list", []) else ""
            print("  · %s %s%s" % (v["package"], v["version"], mark))
    else:
        print("  （没有）")
    print("\n本地库：")
    for s in r["stores"]:
        print("  · %s / %s" % (s["package"], s["name"]))
        print("    文件 %d 个（ldb %d），%s" % (s["files"], s["ldb"], human_size(s["bytes"])))
        print("    键 %s 个，最大序号 %s，比较器 %s"
              % (s["keys"], s["max_seq"], s["comparator"] or "（没读到）"))
        if s["log"]:
            print("    日志 %s：%d 条记录，%s"
                  % (s["log"], s["log_records"],
                     "完整" if s["log_clean"] else "尾部不完整"))
        else:
            print("    日志：没有（不影响备份与还原）")
    print("\n结论：")
    if r["warnings"]:
        for w in r["warnings"]:
            print("  ! " + w)
    else:
        print("  · 全部正常：库读取正常，结构与此前完成全流程验证的版本（%s）一致，可执行备份与恢复。"
              % r["tested"])
    return 0


def cmd_info(args):
    info = Whiteboard(args.file).summary_info()
    print(json.dumps(info, ensure_ascii=False, indent=2))
    return 0


def cmd_export(args):
    p = args.file
    out = args.out or os.path.join(os.path.dirname(os.path.abspath(p)))
    ensure_dir(out)
    stem = os.path.splitext(os.path.basename(p))[0]

    wb = Whiteboard(p)
    ir = os.path.join(out, stem + ".board.json")
    with open(ir, "w", encoding="utf-8") as f:
        json.dump(wb.export_ir(), f, ensure_ascii=False, indent=1)
    print("已导出 %s" % ir)
    info = wb.summary_info()
    rep = os.path.join(out, stem + ".report.md")
    with open(rep, "w", encoding="utf-8") as f:
        f.write(render_report(info, wb))
    print("已导出 %s" % rep)
    svg = wb.export_svg()
    if svg:
        sp = os.path.join(out, stem + ".svg")
        with open(sp, "w", encoding="utf-8") as f:
            f.write(svg)
        print("已导出 %s" % sp)
    else:
        print("（该文件没有可识别的几何字段，跳过 SVG）")
    txts = wb.text_content()
    if txts:
        tp = os.path.join(out, stem + ".strings.txt")
        with open(tp, "w", encoding="utf-8") as f:
            f.write("\n".join(txts))
        print("已导出 %s（%d 条字符串）" % (tp, len(txts)))
    for bid, kind, raw in wb.media():
        mp = os.path.join(out, media_export_name(stem, bid, kind))
        with open(mp, "wb") as f:
            f.write(raw)
        print("已导出 %s" % mp)
    return 0


def render_report(info, wb):
    L = ["# 白板文件分析报告", "",
         "- 文件：`%s`" % info["path"],
         "- 大小：%s（%d 字节）" % (human_size(info["size"]), info["size"]),
         "- 容器 ID：`%s`" % info["container_id"],
         "- 容器：%d 棵树 / %d 个条目 / %d 个 blob / %d 条 op"
         % (info["trees"], info["entries"], info["blobs"], info["ops"]),
         "- 树版本：SharedTree %s，增量编辑 %d 条"
         % (info["tree_version"], info["edits"]),
         "- 节点总数：%d" % info["nodes"],
         "- 画布一级对象：%d" % info["canvas_items"], "",
         "## 对象类型分布", "", "| 类型 | UUID | 特征字段 | 数量 |", "|---|---|---|---|"]
    for t in info["types"][:30]:
        L.append("| %s | `%s` | %s | %d |"
                 % (t["name"], t["uuid"], ", ".join(t["traits"]) or "—", t["count"]))
    txt = wb.text_content()
    if txt:
        L += ["", "## 可读文本（前 50 条）", ""]
        for s in txt[:50]:
            L.append("- %s" % s.replace("\n", " "))
    L += ["", "## 说明", "",
          "`.whiteboard` 是微软 Fluid/ODSP 容器：外层是 JSON 快照（trees + blobs），",
          "白板内容在 `blobs[].content`（base64）解码后的 SharedTree 快照里。",
          "本工具能把容器与整棵树 **无损** 转成 JSON 并原样重建；",
          "但画布对象（SurShape/SurPlainText/SurSqink…）的几何字段存放在微软未公开的内核结构中，",
          "没有官方文档，也没有可验证的真实样本时无法保证还原成矢量图。", ""]
    return "\n".join(L)


def cmd_build(args):
    with open(args.ir, encoding="utf-8") as f:
        ir = json.load(f)
    if ir.get("format") != "mswb-ir/1" or not isinstance(ir.get("container"), dict):
        raise ValueError("不是本工具导出的 .board.json")
    data = json.dumps(ir["container"], ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    with open(args.out, "wb") as f:
        f.write(data)
    # 往返自检
    wb = Whiteboard(args.out)
    same = json.dumps(wb.data, ensure_ascii=False, sort_keys=True) == \
        json.dumps(ir["container"], ensure_ascii=False, sort_keys=True)
    print("已生成 %s（%s）" % (args.out, human_size(len(data))))
    print("往返一致性：%s" % ("通过" if same else "不一致！"))
    return 0 if same else 3


def cmd_check(args):
    r = classify_board_file(args.file)
    print("文件：%s（%s）" % (r["path"], human_size(r["size"])))
    print("判定：%s" % r["verdict_text"])
    print("\n证据：")
    for e in r["evidence"]:
        print("  · %s" % e)
    if r["texts"]:
        print("\n文本：%s" % " / ".join(t.strip()[:40] for t in r["texts"]))
    if r["verdict"] == "synthetic":
        print("\n说明：该文件结构合规，但其中的画布对象并非应用导出的原生对象；"
              "官方应用无法读取其几何数据，不应视为可用的应用存档。")
    if args.verbose:
        print("\n路径清单：")
        for p in r["paths"]:
            print("  ", p)
    return 0 if r["verdict"] in ("native", "synthetic") else 4


def cmd_svg(args):
    src = args.input
    dst = args.output or (os.path.splitext(src)[0] + ".png")
    ok, msg = svg_to_png(src, dst, width=args.width, height=args.height)
    if not ok:
        print("渲染失败：%s" % msg)
        return 4
    print("SVG → PNG：%s（%s）" % (dst, human_size(os.path.getsize(dst))))
    print("用途：在应用中通过「插入 → 图片」插入该 PNG；如需可编辑墨迹，"
          "可在应用内对选中图片执行墨迹转换（ConvertImageToInk）。本工具不模拟该步骤。")
    return 0


def do_pack(archive, out_path=None, progress=None):
    """把备份目录打成单个迁移包（zip，含清单）。

    先写入临时文件，成功后再替换目标文件；输出落在存档目录内时不会把自己打进包里。
    """
    log = progress or (lambda m: None)
    with _phase(0.0, 1.0):
        _prog(0.0, "prepare")
        with _phase(0.0, 0.12):
            root, tmp = load_archive(archive)
        try:
            out = os.path.abspath(out_path or (os.path.abspath(archive).rstrip("\\/") + ".mswbpack"))
            ensure_dir(os.path.dirname(out))
            part = out + ".part"
            if os.path.exists(part):
                os.remove(part)
            files = []
            for dirpath, _d, filenames in os.walk(root):
                for fn in sorted(filenames):
                    p = os.path.join(dirpath, fn)
                    ap = os.path.abspath(p)
                    if ap == out or ap == part:
                        continue          # 输出文件在存档目录内时跳过自身
                    files.append(p)
            total = len(files) or 1
            try:
                with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
                    for fi, p in enumerate(files, 1):
                        rel = os.path.relpath(p, root)
                        z.write(p, rel)
                        log("打包 %s（%s）" % (rel, human_size(os.path.getsize(p))))
                        _prog(0.12 + 0.88 * fi / total, "pack", fi, total)
                os.replace(part, out)
            except BaseException:
                try:
                    if os.path.isfile(part):
                        os.remove(part)
                except OSError:
                    pass
                raise
            return out
        finally:
            cleanup_archive(tmp)


def do_unpack(pack_path, out_dir=None, progress=None):
    """校验并展开迁移包，返回 (落地目录, 校验结果)。

    展开失败或校验未通过时删除本次展开的目录，返回 (None, 校验结果)。
    """
    log = progress or (lambda m: None)
    out_dir = out_dir or default_out_dir()
    ensure_dir(out_dir)
    name = os.path.splitext(os.path.basename(pack_path))[0]
    dest = os.path.join(out_dir, name)
    n = 1
    while os.path.exists(dest):
        dest = os.path.join(out_dir, "%s (%d)" % (name, n))
        n += 1
    ensure_dir(dest)
    try:
        with _phase(0.0, 1.0):
            _prog(0.0, "prepare")
            with _phase(0.0, 0.45):
                try:
                    with zipfile.ZipFile(pack_path) as z:
                        _safe_extract_zip(z, dest)
                except Exception as e:  # noqa: BLE001
                    raise RuntimeError("迁移包无法读取或已损坏（%s：%s）" % (type(e).__name__, e)) from None
            root = dest
            if not os.path.isfile(os.path.join(root, MANIFEST_NAME)):
                found = None
                for sub in sorted(os.listdir(dest)):
                    cand = os.path.join(dest, sub)
                    if os.path.isdir(cand) and os.path.isfile(os.path.join(cand, MANIFEST_NAME)):
                        found = cand
                        break
                if not found:
                    raise RuntimeError("迁移包内缺少 manifest.json，不是有效的存档")
                root = found
            with _phase(0.45, 1.0):
                v = do_verify(root)
            log("校验：完好 %d / 不符 %d / 缺失 %d" % (v["ok"], v["bad"], v["missing"]))
            if v["bad"] or v["missing"] or v["problems"]:
                for kind, rel in v["problems"][:5]:
                    log("  ! %s：%s" % (kind, rel))
                shutil.rmtree(dest, ignore_errors=True)
                return None, v
            return root, v
    except BaseException:
        shutil.rmtree(dest, ignore_errors=True)
        raise


def cmd_pack(args):
    out = do_pack(args.archive, args.output, progress=lambda m: print("· " + m))
    print("\n迁移包：%s（%s）" % (out, human_size(os.path.getsize(out))))
    print("在目标设备上执行：mswb unpack \"%s\" -o D:\\某目录" % os.path.basename(out))
    return 0


def cmd_unpack(args):
    root, v = do_unpack(args.pack, args.out, progress=lambda m: print("· " + m))
    print("\n校验：完好 %d / 不符 %d / 缺失 %d" % (v["ok"], v["bad"], v["missing"]))
    for kind, rel in v["problems"][:10]:
        print("  ! %s：%s" % (kind, rel))
    if root is None:
        print("迁移包内容不完整，本次展开内容已清除，请勿用于还原。")
        return 4
    print("\n落地目录：%s" % root)
    print("写回本机应用数据：mswb restore \"%s\" --yes（请先完全退出 Microsoft Whiteboard）" % root)
    return 0


def cmd_selftest(args):
    print("%s v%s 自检" % (TOOL, VERSION))
    print("-" * 60)
    ok = True

    # 1 数据源
    stores = find_stores()
    files = find_board_files()
    print("1. 数据源：%d 个本地库，%d 个白板文件" % (len(stores), len(files)))
    ok &= True

    # 2 LevelDB
    if stores:
        kv = read_leveldb(stores[0]["path"])
        print("2. LevelDB：读到 %d 个键（%s）"
              % (len(kv), "通过" if kv else "失败"))
        ok &= bool(kv)
    else:
        print("2. LevelDB：跳过（没有本地库）")

    # 3 .whiteboard 解析 + 往返
    ms = [f for f in files if f["path"].lower().endswith(".whiteboard")]
    if ms:
        wb = Whiteboard(ms[0]["path"])
        info = wb.summary_info()
        b1 = wb.rebuild_bytes()
        tmp = os.path.join(tempfile.gettempdir(), "_mswb_selftest.whiteboard")
        with open(tmp, "wb") as f:
            f.write(b1)
        wb2 = Whiteboard(tmp)
        same = json.dumps(wb.data, sort_keys=True, ensure_ascii=False) == \
            json.dumps(wb2.data, sort_keys=True, ensure_ascii=False)
        os.remove(tmp)
        print("3. .whiteboard：%d 节点 / %d 画布对象，往返%s"
              % (info["nodes"], info["canvas_items"], "通过" if same else "失败"))
        ok &= same
    else:
        print("3. .whiteboard：跳过（没有样本）")

    # 4 甄别
    if ms:
        r = classify_board_file(ms[0]["path"])
        print("4. 甄别：%s → %s" % (os.path.basename(r["path"]), r["verdict_text"]))
        ok &= r["verdict"] in ("native", "synthetic")
    else:
        print("4. 甄别：跳过（没有样本）")
    print("   已跳过的 .zclboard：%d 个（不处理）" % FOREIGN_SKIPPED["count"])

    print("-" * 60)
    print("结论：%s" % ("全部通过" if ok else "存在失败项"))
    return 0 if ok else 1


def build_parser():
    ap = argparse.ArgumentParser(
        prog="mswb", description="%s — Microsoft Whiteboard 本地数据备份与迁移" % TOOL)
    ap.add_argument("-v", "--version", action="version", version="%s %s" % (TOOL, VERSION))
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("scan", help="扫描本机白板数据源")
    p.set_defaults(func=cmd_scan)

    p = sub.add_parser("backup", help="全量备份")
    p.add_argument("-o", "--out", help="输出目录（默认 文档\\MSWB-存档）")
    p.add_argument("--no-zip", action="store_true", help="不生成 zip")
    p.add_argument("--keep", type=int, help="备份后最多保留多少份存档（0 不清理；默认取设置）")
    p.set_defaults(func=cmd_backup)

    p = sub.add_parser("autobackup", help="自动备份一次（按设置保留最新 N 份，供定时任务调用）")
    p.add_argument("--keep", type=int, help="最多保留多少份存档（覆盖设置）")
    p.set_defaults(func=cmd_autobackup)

    p = sub.add_parser("verify", help="校验备份")
    p.add_argument("archive")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("list", help="列出备份内容")
    p.add_argument("archive")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("restore", help="恢复备份到本机")
    p.add_argument("archive")
    p.add_argument("--to", help="目标目录（默认本机对应包目录）")
    p.add_argument("--as", dest="as_name",
                   help="强制写到这个名字的库目录（默认自动跟随应用当前用的目录名）")
    p.add_argument("--yes", action="store_true", help="确认覆盖")
    p.add_argument("--force", action="store_true", help="本地库被占用时强制继续")
    p.set_defaults(func=cmd_restore)

    p = sub.add_parser("merge", help="融合两份存档（并成一份，图库同时保留双方全部白板）")
    p.add_argument("base", help="底库：本地库目录 / 备份存档 / 备份 zip / 迁移包")
    p.add_argument("extra", help="待并入库：本地库目录 / 备份存档 / 备份 zip / 迁移包")
    p.add_argument("-o", "--out", help="输出目录（默认 文档\\MSWB-存档\\MSWB-Merged-<时间>）")
    p.add_argument("--apply", action="store_true", help="融合后写入本机白板（需 --yes，会先自动备份当前库）")
    p.add_argument("--to", help="写入的目标包目录（默认本机对应包目录）")
    p.add_argument("--yes", action="store_true", help="确认写入本机")
    p.add_argument("--force", action="store_true", help="本地库被占用时强制继续")
    p.set_defaults(func=cmd_merge)

    p = sub.add_parser("mark", help="创建还原点（记录当前数据状态）")
    p.add_argument("--to", help="包目录（默认本机 %LOCALAPPDATA%\\Packages）")
    p.set_defaults(func=cmd_mark)

    p = sub.add_parser("rollback", help="恢复历史版本（回到某次写入前的状态）")
    p.add_argument("stamp", nargs="?", help="时间点，可只写前几位（如 20261213）；不给就用最近一个")
    p.add_argument("--list", action="store_true", help="只列出来，不动数据")
    p.add_argument("--to", help="包目录（默认本机 %LOCALAPPDATA%\\Packages）")
    p.add_argument("--yes", action="store_true", help="确认恢复")
    p.add_argument("--force", action="store_true", help="本地库被占用时强制继续")
    p.set_defaults(func=cmd_rollback)

    p = sub.add_parser("dump", help="解析本地库")
    p.add_argument("--store", help="本地库目录（默认自动找第一个）")
    p.add_argument("-o", "--out")
    p.set_defaults(func=cmd_dump)

    p = sub.add_parser("info", help="查看白板文件结构")
    p.add_argument("file")
    p.set_defaults(func=cmd_info)

    p = sub.add_parser("export", help="导出白板文件")
    p.add_argument("file")
    p.add_argument("-o", "--out")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("build", help="由 JSON 重建 .whiteboard")
    p.add_argument("ir")
    p.add_argument("-o", "--out", required=True)
    p.set_defaults(func=cmd_build)

    p = sub.add_parser("pack", help="把备份打成迁移包")
    p.add_argument("archive")
    p.add_argument("-o", "--output")
    p.set_defaults(func=cmd_pack)

    p = sub.add_parser("unpack", help="校验并展开迁移包")
    p.add_argument("pack")
    p.add_argument("-o", "--out")
    p.set_defaults(func=cmd_unpack)

    p = sub.add_parser("check", help="甄别 .whiteboard 真伪")
    p.add_argument("file")
    p.add_argument("-v", "--verbose", action="store_true")
    p.set_defaults(func=cmd_check)

    p = sub.add_parser("svg", help="SVG 渲染成 PNG")
    p.add_argument("input")
    p.add_argument("-o", "--output")
    p.add_argument("--width", type=int, default=2000)
    p.add_argument("--height", type=int, default=1500)
    p.set_defaults(func=cmd_svg)

    p = sub.add_parser("selftest", help="自检")
    p.set_defaults(func=cmd_selftest)

    p = sub.add_parser("doctor", help="兼容性检查（版本变更前后执行）")
    p.set_defaults(func=cmd_doctor)
    return ap


def main(argv=None):
    ap = build_parser()
    args = ap.parse_args(argv)
    if not getattr(args, "func", None):
        ap.print_help()
        return 1
    try:
        return args.func(args)
    except Exception as e:
        print("错误：%s" % e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
