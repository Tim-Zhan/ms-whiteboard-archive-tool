#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
mswb_i18n.py — 界面文案、使用指引与多语言支持
==============================================
MSWB 存档工具（MSWB Archive Tool）的多语言模块。

支持语言：简体中文（zh-CN）、English（en）。
本模块只包含字符串与纯函数，不依赖 tkinter，可单独导入测试：
  - T(key, **kw)            取当前语言的界面文案
  - state_lines(facts)      根据本机状态生成状态行
  - diagnose(facts)         根据本机状态给出建议下一步
  - disclaimer_text()       使用须知 / 免责声明
  - about_text(version)     关于本工具
  - guide_topics()          使用指引场景列表与正文
"""

import ctypes
import json
import locale
import os
import time

LANGS = [("zh-CN", "简体中文"), ("en", "English")]
DEFAULT_LANG = "zh-CN"
LANG = DEFAULT_LANG

_SETTINGS_FILE = "settings.json"
_SETTINGS_DIR = "MSWB-ArchiveTool"


# =============================================================================
# 语言管理
# =============================================================================
def valid_lang(code):
    return code if code in dict(LANGS) else None


def lang_display(code):
    return dict(LANGS).get(code, code)


def detect_system_lang():
    """按系统界面语言选择默认语言：中文系统用简体中文，其余用 English。"""
    code = ""
    try:
        if os.name == "nt":
            langid = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            code = "zh-CN" if (langid & 0x3FF) == 0x04 else "en"
            return code
    except Exception:  # noqa: BLE001
        pass
    try:
        loc = locale.getlocale()[0] or ""
    except Exception:  # noqa: BLE001
        loc = ""
    return "zh-CN" if loc.lower().startswith("zh") else "en"


def settings_path():
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    return os.path.join(base, _SETTINGS_DIR, _SETTINGS_FILE)


def load_lang():
    """读取已保存的界面语言；没有记录时按系统语言推断。"""
    try:
        with open(settings_path(), encoding="utf-8") as f:
            code = (json.load(f) or {}).get("lang")
        if valid_lang(code):
            return code
    except (OSError, ValueError):
        pass
    return detect_system_lang()


def save_lang(code):
    """保存界面语言到用户配置目录；失败时静默忽略（不影响使用）。"""
    if not valid_lang(code):
        return False
    p = settings_path()
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        data = {}
        try:
            with open(p, encoding="utf-8") as f:
                old = json.load(f)
            if isinstance(old, dict):
                data.update(old)
        except (OSError, ValueError):
            pass
        data["lang"] = code
        with open(p, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return True
    except OSError:
        return False


def set_lang(code):
    global LANG
    LANG = valid_lang(code) or DEFAULT_LANG
    return LANG


def get_lang():
    return LANG


def T(key, **kw):
    """取当前语言文案；缺失时回退到简体中文，再缺失则返回 key 本身。"""
    table = STRINGS.get(LANG) or STRINGS[DEFAULT_LANG]
    val = table.get(key)
    if val is None:
        val = STRINGS[DEFAULT_LANG].get(key, key)
    if kw:
        try:
            return val.format(**kw)
        except (KeyError, IndexError, ValueError):
            return val
    return val


# =============================================================================
# 界面文案（键必须在两种语言中完全一致）
# =============================================================================
STRINGS = {
    # ------------------------------------------------------------------ zh-CN
    "zh-CN": {
        # 通用
        "app.title": "MSWB 存档工具",
        "app.subtitle": "本地数据 · 备份 / 校验 / 迁移",
        "lang.label": "语言",
        "status.ready": "就绪",
        "status.error": "出错",
        "dlg.ok": "确定",
        "dlg.cancel": "取消",
        "dlg.busy.title": "请稍候",
        "dlg.busy.msg": "当前仍有任务在执行，请等待完成。",
        "dlg.error.title": "操作失败",
        "dlg.open_failed.title": "无法打开",
        "dlg.open_failed.msg": "{path}\n{err}",
        "log.callback_error": "✗ 界面回调异常：{err}",
        "problem.line": "  ! {kind}：{rel}",

        # 页签
        "tab.overview": "概览",
        "tab.guide": "使用指引",
        "tab.backup": "高级 · 备份恢复",
        "tab.store": "高级 · 本地库",
        "tab.file": "高级 · 白板文件",
        "tab.conv": "高级 · 迁移包",

        # 操作名称
        "action.backup": "① 保存存档",
        "action.restore": "② 还原存档",
        "action.pack": "③ 导出迁移包",
        "action.import": "④ 导入迁移包",
        "action.rollback": "⑤ 恢复历史版本",
        "action.mark": "⑥ 创建还原点",
        "action.merge": "⑦ 融合两份存档",
        "action.doctor": "兼容性检查",
        "action.refresh": "刷新",
        "action.short.backup": "① 保存存档",
        "action.short.restore": "② 还原存档",
        "action.short.pack": "③ 导出迁移包",
        "action.short.import": "④ 导入迁移包",
        "action.short.rollback": "⑤ 恢复历史版本",
        "action.short.mark": "⑥ 创建还原点",
        "action.auto": "自动备份设置…",

        # 免责声明
        "disclaimer.title": "使用须知 / 免责声明",
        "disclaimer.body": (
            "使用须知 / 免责声明\n\n"
            "1. 本工具是第三方开源工具，与微软（Microsoft）无关，未获其授权或背书；\n"
            "   Microsoft Whiteboard 是微软的商标。\n\n"
            "2. 本工具直接读写应用本地数据库（LevelDB）。任何直接改库的操作都有风险：\n"
            "   Microsoft 不保证其接受第三方写入的数据，亦不保证升级或降级后的兼容性。\n\n"
            "3. 本工具在每次写入前自动创建整库备份并核对文件数，不一致则中止；\n"
            "   同时提供「恢复历史版本」与「创建还原点」两项回退机制。\n"
            "   但备份的存在不构成数据可恢复的保证。\n"
            "   建议另行保留多份独立存档，存放于不同磁盘或网络存储。\n\n"
            "4. 使用前请自行确认对相关数据具有处理权限。因使用本工具造成的数据丢失、\n"
            "   数据损坏、业务中断或其他后果，由使用者自行承担，作者不承担责任。\n\n"
            "5. 本工具按“原样”（AS IS）提供，不附带任何明示或暗示的担保。\n"
            "   如不同意上述条款，请勿使用。\n\n"
            "如无异议，请关闭本提示以继续。「使用指引」页提供各场景的详细操作说明。"
        ),

        # 概览页
        "ov.heading": "Microsoft Whiteboard 存档管理",
        "ov.state.checking": "正在检查…",
        "ov.btn.open_dir": "打开存档目录",
        "ov.btn.about": "关于本工具",
        "ov.btn.guide": "使用指引",
        "ov.b1.desc": "创建当前白板数据的完整存档。\n适用于重装、迁移或重大变更前。",
        "ov.b2.desc": "从历史存档中恢复白板数据。\n写入前自动创建备份。",
        "ov.b3.desc": "将最近一次存档打包为迁移文件，\n输出至桌面。",
        "ov.b4.desc": "校验迁移文件后写入本机。\n支持 .mswbpack、.zip 及存档目录。",
        "ov.b5.desc": "将数据恢复至指定历史状态。\n写入前自动创建备份。",
        "ov.b6.desc": "手动创建还原点，记录当前数据状态。\n可在 ⑤ 的列表中选择恢复。",
        "ov.b7.desc": "把当前白板与另一份存档并成一份：两份存档里的白板都会出现在图库里，内容各自保留。\n融合完成后可直接写入本机白板（写入前自动备份当前库）。",
        "ov.note1": "说明：Microsoft Whiteboard 未提供文件级导入/导出功能。本工具以整库快照方式"
                    "完成备份与迁移；跨设备使用时，请先 ③ 导出迁移包，再于目标设备 ④ 导入。",
        "ov.note2": "自 2.6.0 起支持「融合存档」：在「融合存档」页把两份各自独立的白板库并成"
                    "一份，融合后图库同时列出双方全部白板、各自内容逐张可打开（两份输入不会被改动）。",
        "ov.note3": "本工具为第三方软件，与 Microsoft Corporation 无关联。写入前自动备份，"
                    "但仍建议保留多份独立存档。详见「关于本工具」中的免责声明。",

        # 状态行（概览与指引页共用）
        "state.data": "本机数据：{n} 个库，共 {size}",
        "state.nodata": "未检测到本机白板数据（应用未启动或已卸载）",
        "state.lastbak": "最近存档：{when}（{files} 个文件，{size}）　共 {n} 份",
        "state.nobak": "尚无存档。请先执行 ① 保存存档。",
        "state.rollbacks": "可恢复的历史版本：{n} 个，最近一次 {when}（⑤ 恢复历史版本）",
        "state.norollbacks": "可恢复的历史版本：无（还原、导入前自动创建，⑥ 可手动创建）",
        "state.running": "应用状态：Microsoft Whiteboard 正在运行（写入类操作前需关闭）",
        "state.notrunning": "应用状态：Microsoft Whiteboard 未运行",
        "state.advice": "建议：{text}",

        # 使用指引页
        "guide.heading": "使用说明与指引",
        "guide.subtitle": "根据本机当前状态给出建议，并按场景提供分步操作说明。",
        "guide.state.title": "当前状态与建议",
        "guide.state.refresh": "刷新状态",
        "guide.state.advice_head": "建议下一步",
        "guide.state.quick": "快捷操作：",
        "guide.topics.title": "场景指引",
        "guide.content.empty": "在左侧选择一个场景查看详细步骤。",
        "guide.run_action": "执行本场景操作：{name}",

        # 关闭应用
        "close.title": "Microsoft Whiteboard 正在运行",
        "close.msg": "写入数据前需关闭 Microsoft Whiteboard。\n\n是否立即关闭？未保存的内容将丢失。",
        "close.fail.title": "无法关闭应用",
        "close.fail.msg": "未能完全关闭，请手动关闭后重试。",

        # 选择存档
        "choose.title": "选择存档",
        "choose.default_title": "选择要还原的存档",
        "choose.header": "{title}（按时间倒序排列）",
        "choose.item": "{when}    {size}    {files} 个文件",

        # 还原 / 导入
        "apply.label.restore": "还原",
        "apply.label.import": "导入",
        "apply.confirm.title": "确认{label}",
        "apply.confirm.msg": "将使用以下存档替换本机数据：\n\n{path}\n\n"
                             "现有数据将被替换；替换前自动创建备份，可使用 ⑤ 恢复。是否继续？",
        "apply.verify_failed": "存档校验未通过（{n} 项问题，如：{kind}：{rel}），已中止。",
        "apply.done.title.restore": "还原完成",
        "apply.done.title.import": "导入完成",
        "apply.done.line": "{dest}\n　{files} 个文件，复核 {ok} 一致 / {bad} 不符",
        "apply.done.msg": "{lines}\n\n请启动 Microsoft Whiteboard 确认结果。"
                          "如结果不符预期，可使用 ⑤ 恢复历史版本。",
        "apply.run.restore": "正在还原",
        "apply.run.import": "正在导入",
        "list.sep": "、",
        "guide.advice.line": "▶ {title}：{body}",

        # ① 保存存档
        "bak.run": "正在创建存档",
        "bak.dlg.title": "存档已创建",
        "bak.log.done": "✓ 存档：{arc}（{files} 个文件，{size}）",
        "bak.dlg.first_problem": "\n首个问题：{kind} {rel}",
        "bak.dlg.msg": "存档已创建：\n\n{arc}\n\n{files} 个文件，{size}\n"
                       "校验结果：完好 {ok}，不符 {bad}，缺失 {missing}{extra}\n\n{verdict}",
        "bak.dlg.verdict_ok": "存档校验通过，可以使用。",
        "bak.dlg.verdict_bad": "存档校验未通过，请勿使用这份存档。请重新「保存存档」；"
                               "如仍失败，可将上述信息反馈到项目的 Issues 页面。",
        "bak.dlg.ask_open": "{msg}\n\n是否打开存档目录？",

        # ② 还原存档
        "restore.no_archive.title": "无可用存档",
        "restore.no_archive.msg": "请先执行 ① 保存存档。",

        # ③ 导出迁移包
        "pack.run": "正在打包",
        "pack.dlg.title": "迁移包已导出",
        "pack.dlg.msg": "文件路径：\n{path}\n\n大小：{size}\n\n"
                        "在目标设备上运行本工具，执行 ④ 导入迁移包。",

        # ④ 导入迁移包
        "import.choose.title": "选择导入来源",
        "import.choose.msg": "是：选择迁移文件（.mswbpack / .zip）\n"
                             "否：选择存档目录\n"
                             "取消：终止操作",
        "import.dlg.file_title": "选择迁移文件",
        "import.dlg.dir_title": "选择存档目录（需包含 index.json）",
        "import.ft.mswbpack": "白板存档",
        "import.ft.zip": "压缩包",
        "import.ft.all": "全部文件",

        # ⑤ 恢复历史版本
        "rb.dialog.title": "恢复历史版本",
        "rb.dialog.header": "每次写入数据前自动创建备份。\n按时间倒序排列，请选择要恢复的时间点。",
        "rb.dialog.item": "{when}{manual}    {stores} 个库  {files} 个文件  {size}",
        "rb.dialog.manual": "（手动还原点）",
        "rb.btn.restore": "恢复",
        "rb.none.title": "无可用的历史版本",
        "rb.none.msg": "备份仅在写入操作前自动创建（② 还原、④ 导入）。\n\n"
                       "本机暂无此类记录。\n"
                       "如需立即创建，请执行 ① 保存存档 或 ⑥ 创建还原点。",
        "rb.confirm.title": "确认恢复",
        "rb.confirm.msg": "将把本机数据恢复至 {when} 的状态。\n\n"
                          "· 当前数据将先备份，可再次恢复\n"
                          "· 仅修改应用本地数据，不影响「文档\\MSWB-存档」中的存档",
        "rb.done.line": "{dest}\n　{files} 个文件，复核 {ok} 一致 / {bad} 不符",
        "rb.done.title": "恢复完成",
        "rb.done.title_bad": "恢复完成（部分文件校验不符）",
        "rb.done.msg": "{lines}\n\n请启动 Microsoft Whiteboard 确认结果。"
                       "如需其他版本，可再次执行 ⑤。",
        "rb.run": "正在恢复",

        # ⑥ 创建还原点
        "mark.running.msg": "应用运行时数据可能正在写入，此时创建的还原点可能不完整。\n"
                            "建议先完全关闭应用。\n\n仍要继续？",
        "mark.done.title": "还原点已创建",
        "mark.done.msg": "已创建：{stores} 个库，共 {files} 个文件，{size}。\n\n"
                         "恢复方式：⑤ 恢复历史版本 → 选择「{when}（手动还原点）」\n"
                         "（还原点位于 LocalState 目录，与当前数据同盘）",
        "mark.run": "正在创建还原点",

        # 兼容性检查
        "doctor.run": "正在检查兼容性",
        "doctor.title": "兼容性检查",
        "doctor.store.files": "　文件 {files}（ldb {ldb}），{size}",
        "doctor.store.keys": "　键 {keys} 个，比较器 {comp}",
        "doctor.store.comp_unknown": "未读取到",
        "doctor.store.log": "　日志 {log}：{recs} 条，{state}",
        "doctor.store.log_clean": "日志完整",
        "doctor.store.log_trunc": "日志尾部不完整（按 LevelDB 规则丢弃截断记录）",
        "doctor.store.nolog": "　日志：没有（不影响备份与还原）",
        "doctor.versions": "应用版本：{vers}\n已验证版本：{tested}\n\n{lines}\n\n{body}",
        "doctor.versions_unknown": "未知",
        "doctor.warnings_head": "注意事项（{n} 条）：\n\n{body}",
        "doctor.warning_line": "· {w}",
        "doctor.all_ok": "全部检查项正常。",
        "doctor.nodata": "（未检测到白板数据）",

        # 关于
        "about.title": "关于本工具",

        # 高级 · 备份恢复
        "adv.backup.title": "本机数据源",
        "adv.backup.hint": "应用的本地数据（LevelDB 库 + 图片资源）及磁盘上的 .whiteboard 文件。",
        "adv.backup.col.kind": "类型",
        "adv.backup.col.name": "名称",
        "adv.backup.col.size": "大小",
        "adv.backup.col.path": "路径",
        "adv.backup.kind.store": "本地库",
        "adv.backup.kind.board": "白板文件",
        "adv.backup.btn.rescan": "重新扫描",
        "adv.backup.chk.zip": "同时打包成 zip",
        "adv.backup.btn.pickdir": "选择备份位置…",
        "adv.backup.btn.backup": "立即备份",
        "adv.backup.sec.restore": "恢复 / 校验",
        "adv.backup.hint.restore": "选择备份目录或 zip 文件，校验完整性后恢复至本机。",
        "adv.backup.btn.verify": "校验",
        "adv.backup.btn.restore": "恢复",
        "adv.backup.dlg.pickdir": "选择备份位置",
        "adv.backup.dlg.pickarchive": "选择备份",
        "adv.backup.ft.zip": "备份包",
        "adv.backup.ft.manifest": "目录内 manifest",
        "adv.backup.ft.all": "全部文件",
        "adv.backup.done.log1": "✓ 备份完成：{arc}",
        "adv.backup.done.log2": "  {files} 个文件，{size}",
        "adv.backup.done.log3": "  压缩包：{z}",
        "adv.backup.done.title": "存档已创建",
        "adv.backup.done.msg": "存档位置：\n{arc}\n\n是否打开该目录？",
        "adv.backup.run": "正在备份（数据量较大时可能耗时较长）",
        "adv.backup.tip.empty": "请先选择存档目录或 zip 文件。",
        "adv.backup.verify.line": "条目 {entries} 个，共 {size}\n完好 {ok}　不符 {bad}　缺失 {missing}",
        "adv.backup.verify.title": "校验结果",
        "adv.backup.verify.bad": "{msg}\n\n存在问题，详见日志。",
        "adv.backup.verify.ok": "{msg}\n\n校验通过，存档完整。",
        "adv.backup.run.verify": "正在校验（逐个算 SHA-256）",
        "adv.backup.confirm.title": "确认恢复",
        "adv.backup.confirm.msg": "恢复会用备份里的数据覆盖本机白板应用的本地库。\n\n"
                                  "· 请先完全退出 Microsoft Whiteboard（含任务栏托盘）\n"
                                  "· 现有数据将先另存为 .pre-restore-时间戳\n\n是否继续？",
        "adv.backup.restore.log": "✓ {store} → {dest}（{files} 个文件）",
        "adv.backup.restore.done_title": "恢复完成",
        "adv.backup.restore.done_title_bad": "恢复完成（部分文件校验不符）",
        "adv.backup.restore.done.msg": "{lines}\n\n已恢复。若应用仍显示旧内容，请完全退出后重新启动；"
                                       "如结果不符预期，可使用 ⑤ 恢复历史版本。",
        "adv.backup.restore.run": "正在恢复",
        "status.found": "找到 {stores} 个本地库、{files} 个白板文件",
        "status.found.skipped": "（另有 {n} 个 .zclboard 未收录）",

        # 高级 · 本地库
        "adv.store.head": "解析白板应用的本地库（只读）",
        "adv.store.hint": "本地库为 LevelDB：键值记录及一批图片文件。本页只读解析，"
                          "不依赖微软组件，也不会修改原库。",
        "adv.store.label.dir": "库目录：",
        "adv.store.btn.refresh": "刷新",
        "adv.store.btn.browse": "浏览…",
        "adv.store.btn.stats": "只看统计",
        "adv.store.btn.dump": "导出（键值 + 文本 + 图片资产）",
        "adv.store.btn.opendir": "打开导出目录",
        "adv.store.dlg.pick": "选择 SURFACE-* 本地库目录",
        "adv.store.invalid": "请选择有效的库目录。",
        "adv.store.stats.head": "库目录：{path}\n键数量：{keys}\n值总字节：{size}\n\n最大的 10 条记录：",
        "adv.store.stats.line": "  {size}  key={key}",
        "adv.store.run.stats": "正在读 LevelDB",
        "adv.store.dump.title": "导出完成",
        "adv.store.dump.msg": "已导出到：\n{out}\n\n键 {keys} 个，文本 {texts} 条，图片资产 {assets} 个。",
        "adv.store.run.dump": "正在导出本地库（键值数量可能较多）",
        "adv.store.open.none": "尚未导出，或目录不存在。",

        # 高级 · 白板文件
        "adv.file.head": "打开 .whiteboard 文件",
        "adv.file.hint": "Microsoft Whiteboard 未提供文件级导入/导出接口，磁盘上的 .whiteboard 文件"
                         "需先行甄别。本工具按结构判定它是原生容器、自造合成，还是空壳/损坏。",
        "adv.file.btn.check": "格式甄别",
        "adv.file.btn.info": "结构明细",
        "adv.file.btn.export": "导出全部（JSON / 报告 / SVG）",
        "adv.file.btn.preview": "渲染预览图",
        "adv.file.btn.rebuild": "重建 .whiteboard",
        "adv.file.dlg.pick": "选择白板文件",
        "adv.file.dlg.save": "另存为",
        "adv.file.ft.board": "微软白板",
        "adv.file.invalid": "请选择有效的白板文件。",
        "adv.file.check.result": "判定：{verdict}\n\n{evidence}",
        "adv.file.check.texts": "\n文本：{texts}",
        "adv.file.check.synth": "\n含义：结构合规，但画布对象不是应用导出的原生对象，"
                                "官方应用读不到它的几何。",
        "adv.file.log.check": "甄别 {name} → {verdict}",
        "adv.file.export.title": "导出完成",
        "adv.file.export.log": "✓ 导出 {n} 个文件到 {out}",
        "adv.file.export.msg": "已导出 {n} 个文件至：\n{out}\n\n是否打开该目录？",
        "adv.file.run.export": "正在导出",
        "adv.file.preview.empty": "这个文件没有可渲染的几何内容。",
        "adv.file.preview.dlg": "预览",
        "adv.file.run.preview": "正在生成预览",
        "adv.file.rebuild.only": "只有 .whiteboard 可以重建。",
        "adv.file.rebuild.title": "重建完成",
        "adv.file.rebuild.msg": "{out}\n\n往返一致性：{state}",
        "adv.file.rebuild.ok": "通过（内容零丢失）",
        "adv.file.rebuild.bad": "不一致（可将上述信息反馈到项目的 Issues 页面）",
        "adv.file.rebuild.run": "正在重建",

        # 高级 · 迁移包
        "adv.conv.head": "迁移包：将一台设备的白板状态迁移至另一台",
        "adv.conv.hint": "应用未提供导出/导入入口，此处将整库快照打包为 .mswbpack："
                         "换机、重装或更换硬盘时，先展开校验，再写回本机。",
        "adv.conv.box1": "① 打包（源设备）",
        "adv.conv.box2": "② 展开（目标设备）",
        "adv.conv.label.arc": "备份目录/zip：",
        "adv.conv.label.pack": "迁移包：",
        "adv.conv.btn.usearc": "使用上方所选备份",
        "adv.conv.btn.pack": "打包成 .mswbpack…",
        "adv.conv.tip.pack": "包内含逐文件 SHA-256，可用于跨设备完整性验证",
        "adv.conv.btn.unpack": "展开并校验…",
        "adv.conv.tip.unpack": "展开后逐个文件比对 SHA-256，全部通过后方可还原",
        "adv.conv.tip": "跨设备迁移步骤：\n"
                        "1. 源设备：执行备份并导出 .mswbpack，复制至移动存储或网络位置。\n"
                        "2. 目标设备：启动 Microsoft Whiteboard 一次以生成本地数据目录，随后完全关闭。\n"
                        "3. 目标设备：展开并校验迁移包，确认「完好 N / 不符 0 / 缺失 0」后，在还原页执行还原。\n"
                        "4. 重新启动 Microsoft Whiteboard 确认数据；写入前原数据将另存为 .pre-restore-时间戳。\n\n"
                        "说明：本工具仅处理本地数据，不涉及云端内容。",
        "adv.conv.dlg.pickarc": "选择备份（zip 或 manifest.json）",
        "adv.conv.ft.man": "manifest.json",
        "adv.conv.dlg.pickpack": "选择迁移包",
        "adv.conv.ft.pack": "迁移包",
        "adv.conv.dlg.savepack": "保存迁移包",
        "adv.conv.tip.arc_empty": "请先选择存档目录或 zip 文件。",
        "adv.conv.done.log": "✓ 迁移包：{path}（{size}）",
        "adv.conv.done.title": "打包完成",
        "adv.conv.run.pack": "正在打包",
        "adv.conv.tip.pack_empty": "请先选择 .mswbpack 文件。",
        "adv.conv.unpack.bad_title": "校验未通过",
        "adv.conv.unpack.bad_msg": "完好 {ok}　不符 {bad}　缺失 {missing}\n\n"
                                   "迁移包不完整，本次展开内容已清除，请勿用于还原。",
        "adv.conv.unpack.ok_title": "校验通过",
        "adv.conv.unpack.ok_msg": "展开到：{root}\n\n完好 {ok}　不符 {bad}　缺失 {missing}\n\n"
                                  "可在「概览」页或「高级 · 备份恢复」页使用该目录执行还原。",
        "adv.conv.run.unpack": "正在展开并校验",

        # 进度阶段（进度条文字）
        "prog.stage.prepare": "准备中…",
        "prog.stage.copy": "复制文件 {i}/{n}",
        "prog.stage.zip": "压缩存档 {i}/{n}",
        "prog.stage.unzip": "解压文件 {i}/{n}",
        "prog.stage.verify": "校验文件 {i}/{n}",
        "prog.stage.write": "写入文件 {i}/{n}",
        "prog.stage.recheck": "复核文件 {i}/{n}",
        "prog.stage.savepoint": "备份当前数据 {i}/{n}",
        "prog.stage.pack": "打包文件 {i}/{n}",
        "prog.stage.read": "读取本地库 {i}/{n}",
        "prog.stage.dump": "导出数据 {i}/{n}",
        "prog.stage.analyze": "分析白板文件…",
        "prog.stage.check": "兼容性检查 {i}/{n}",
        "prog.stage.done": "完成",
        "prog.status": "{label} · {stage}（{pct}%）",
        "prog.percent": "{pct}%",

        # 自动备份与保留数量
        "auto.row": "自动备份：{status}",
        "auto.status.off": "已关闭",
        "auto.status.keep": "{period} · 最多保留 {keep} 份存档",
        "auto.status.unlimited": "{period} · 存档数量不限",
        "auto.period.daily": "每天 {time} 自动备份",
        "auto.period.days": "每 {days} 天 {time} 自动备份",
        "auto.period.weekly": "每{weekday} {time} 自动备份",
        "auto.period.weeks": "每 {weeks} 周的{weekday} {time} 自动备份",
        "auto.period.monthly": "每月 {day} 日 {time} 自动备份",
        "auto.period.months": "每 {months} 个月 {day} 日 {time} 自动备份",
        "auto.weekday.MON": "周一",
        "auto.weekday.TUE": "周二",
        "auto.weekday.WED": "周三",
        "auto.weekday.THU": "周四",
        "auto.weekday.FRI": "周五",
        "auto.weekday.SAT": "周六",
        "auto.weekday.SUN": "周日",
        "auto.status.task_missing": "（计划任务未注册）",
        "auto.last": "最近自动备份：{when}",
        "auto.last.never": "尚无",
        "auto.btn.settings": "自动备份设置…",
        "auto.dlg.title": "自动备份与存档保留",
        "auto.dlg.enable": "启用定时自动备份（Windows 计划任务）",
        "auto.dlg.mode": "执行频率",
        "auto.dlg.mode.daily": "按天：每",
        "auto.dlg.days": "天",
        "auto.dlg.mode.weekly": "按周：每",
        "auto.dlg.weeks": "周",
        "auto.dlg.mode.monthly": "按月：每",
        "auto.dlg.months": "个月的第",
        "auto.dlg.month_day": "日",
        "auto.dlg.at": "执行时间（HH:MM）",
        "auto.dlg.keep": "最多保留存档数（0 = 不限制）",
        "auto.dlg.keep.hint": "每次备份（手动或自动）完成后，超出数量的最旧存档（目录与同名 zip）会被自动清理。",
        "auto.dlg.task": "计划任务状态：{state}",
        "auto.task.on": "已注册",
        "auto.task.off": "未注册",
        "auto.dlg.note": "定时备份由 Windows 计划任务在后台执行：即使本工具窗口未打开，也会按计划调用程序完成备份并应用保留数量。按月仅支持 1–28 日（保证每个月都有这一天）。本工具不联网。",
        "auto.dlg.save": "保存并应用",
        "auto.dlg.valid.time": "时间格式应为 HH:MM（00:00–23:59）。",
        "auto.dlg.valid.keep": "保留数量应为 0–999 的整数（0 表示不限制）。",
        "auto.dlg.valid.days": "天数应为 1–365 的整数。",
        "auto.dlg.valid.weeks": "周数应为 1–52 的整数。",
        "auto.dlg.valid.months": "月数应为 1–12 的整数。",
        "auto.dlg.valid.month_day": "日期应为 1–28 的整数（保证每个月都有这一天）。",
        "auto.dlg.saved.title": "自动备份设置已保存",
        "auto.dlg.saved.msg": "{status}\n计划任务：{task}\n最近自动备份：{last}",
        "auto.dlg.sched_fail": "设置已保存，但 Windows 计划任务注册失败：\n{err}\n\n定时自动备份尚未生效，请检查系统任务计划程序或权限。",
        "auto.dlg.task_del_fail": "设置已保存，但移除旧计划任务失败：\n{err}",

        # 判定分类（列表标签）
        "verdict.native": "白板·原生",
        "verdict.synthetic": "白板·合成",
        "verdict.container-only": "白板·空壳",
        "verdict.corrupt": "白板·损坏",
        "verdict.not-fluid": "白板·非容器",

        # 融合存档
        "tab.merge": "融合存档",
        "merge.heading": "融合两份存档：把两份白板库并成一份",
        "merge.hint": "把两份各自独立使用的存档（例如两台电脑上的白板库）并成一份：融合后的库在 Microsoft Whiteboard 图库里同时列出双方的全部白板，各自的内容（手写、文本等）原样保留、逐张可打开。两份输入存档都不会被改动。",
        "merge.box": "选择两份存档和输出位置",
        "merge.label.a": "存档 A（底库）：",
        "merge.label.b": "存档 B（并进来）：",
        "merge.label.out": "输出到：",
        "merge.btn.dir": "文件夹…",
        "merge.btn.zip": "压缩包…",
        "merge.btn.run": "开始融合",
        "merge.btn.apply": "写入本机白板…",
        "merge.btn.open": "打开输出目录",
        "merge.dlg.dir": "选择存档文件夹（备份存档目录，或 SURFACE-159.50 本地库目录）",
        "merge.dlg.zip": "选择存档压缩包（.zip / .mswbpack），或存档里的 manifest.json",
        "merge.dlg.out": "选择输出位置（融合结果会放在这里）",
        "merge.ft.zip": "存档压缩包 / 迁移包",
        "merge.ft.man": "manifest.json（存档清单）",
        "merge.tip.empty": "请先选择存档 A 和存档 B（各自的文件夹或压缩包）。",
        "merge.tip.same": "存档 A 和存档 B 是同一个位置，无需融合。",
        "merge.tip.need_out": "请先完成一次融合（输出位置里要有融合好的库）。",
        "merge.run": "正在融合存档",
        "merge.done.title": "融合完成",
        "merge.done.msg": "融合后的库已生成：\n{path}\n\n图库卡片：{cards} 张\n改号对象：{remapped} 个（同源就地复活融合时为 0）\n\n两份输入存档都没有被改动。确认白板应用已退出后，可点「写入本机白板…」让它生效。",
        "merge.done.log": "✓ 融合完成：{path}（图库卡片 {cards} 张，改号对象 {remapped} 个）",
        "merge.res": "融合结果：{path}（图库卡片 {cards} 张，改号对象 {remapped} 个，新写入 {puts} 个键）",
        "merge.note": "说明：\n· 存档可以是：本工具做的备份存档（文件夹或 zip）、迁移包（.mswbpack），或直接是 LocalState 下的 SURFACE-159.50 本地库目录。\n· 两份存档应为同一代布局（当前 20.11214.x）；如果其中一份是较早版本留下的旧布局（如 52.x 时代保存的存档），融合会提示中止、不会损坏任何数据——先用当前安装的白板打开那份旧库并新建或编辑一块白板（应用会自动升级为当前布局），保存后再融合。\n· 融合只生成新库、不改两份输入；「写入本机白板」会先自动备份当前库（.pre-restore-时间戳），可随时回退。\n· 写入后请完全退出并重新打开 Microsoft Whiteboard 查看。",
        "merge.apply.title": "写入本机白板",
        "merge.apply.msg": "将用融合好的库替换本机白板当前本地库：\n{path}\n\n写入前会自动另存当前库（可回退）。继续吗？",
        "merge.apply.run": "正在写入本机白板",
        "merge.apply.ok_title": "已写入",
        "merge.apply.ok_msg": "融合库已写入：\n{dest}\n（{files} 个文件）\n\n请完全退出并重新打开 Microsoft Whiteboard，图库应同时列出双方的全部白板。",
        "merge.q.no_store.title": "未找到白板数据",
        "merge.q.no_store.msg": "本机还没有 Microsoft Whiteboard 的本地数据。请先启动一次白板；或到「融合存档」页手动选择两份存档进行融合。",
        "merge.q.pick.title": "融合两份存档",
        "merge.q.pick.msg": "将以【当前本机白板数据】为底库，并入另一份存档里的白板。\n\n另一份存档从哪里选择？\n· 「是」：存档压缩包（.zip / .mswbpack）\n· 「否」：存档文件夹（备份存档目录，或 LocalState 下的 SURFACE-159.50）\n· 「取消」：退出",
        "merge.q.dlg.file": "选择另一份存档（zip / .mswbpack / manifest.json）",
        "merge.q.dlg.dir": "选择另一份存档文件夹（备份存档目录或本地库目录）",
        "merge.q.confirm.title": "确认融合",
        "merge.q.confirm.msg": "将把这份存档并进当前本机白板数据：\n{extra}\n\n两份存档都不会被改动；融合只生成一份新库。继续吗？",
        "merge.q.log.base": "底库（当前本机白板数据的快照）：{path}",
        "merge.q.apply.title": "融合完成",
        "merge.q.apply.msg": "融合完成，图库共 {cards} 张卡片。\n\n是否立即写入本机白板？\n· 「是」：自动关闭白板 → 备份当前库 → 写入融合库（重新打开白板即可看到全部白板）\n· 「否」：暂不写入，融合库保存在：\n{path}\n（之后可在「融合存档」页点「写入本机白板…」）",
    },

    # ------------------------------------------------------------------- en
    "en": {
        # Common
        "app.title": "MSWB Archive Tool",
        "app.subtitle": "Local data · Backup / Verify / Migrate",
        "lang.label": "Language",
        "status.ready": "Ready",
        "status.error": "Error",
        "dlg.ok": "OK",
        "dlg.cancel": "Cancel",
        "dlg.busy.title": "Please wait",
        "dlg.busy.msg": "A task is still running. Please wait for it to finish.",
        "dlg.error.title": "Operation failed",
        "dlg.open_failed.title": "Cannot open",
        "dlg.open_failed.msg": "{path}\n{err}",
        "log.callback_error": "✗ UI callback error: {err}",
        "problem.line": "  ! {kind}: {rel}",

        # Tabs
        "tab.overview": "Overview",
        "tab.guide": "Guide",
        "tab.backup": "Advanced · Backup",
        "tab.store": "Advanced · Store",
        "tab.file": "Advanced · Files",
        "tab.conv": "Advanced · Pack",

        # Actions
        "action.backup": "① Save Archive",
        "action.restore": "② Restore Archive",
        "action.pack": "③ Export Migration Pack",
        "action.import": "④ Import Migration Pack",
        "action.rollback": "⑤ Restore History",
        "action.mark": "⑥ Create Restore Point",
        "action.merge": "⑦ Merge Two Archives",
        "action.doctor": "Compatibility Check",
        "action.refresh": "Refresh",
        "action.short.backup": "① Backup",
        "action.short.restore": "② Restore",
        "action.short.pack": "③ Export Pack",
        "action.short.import": "④ Import Pack",
        "action.short.rollback": "⑤ History",
        "action.short.mark": "⑥ Restore Point",
        "action.auto": "Auto Backup Settings…",

        # Disclaimer
        "disclaimer.title": "Before You Start / Disclaimer",
        "disclaimer.body": (
            "Before You Start / Disclaimer\n\n"
            "1. This is a third-party open-source tool. It is not affiliated with, authorized by or\n"
            "   endorsed by Microsoft Corporation. Microsoft Whiteboard is a trademark of Microsoft.\n\n"
            "2. This tool reads and writes the app's local database (LevelDB) directly. Any direct\n"
            "   database modification carries inherent risk: Microsoft does not guarantee that it\n"
            "   will accept data written by third-party tools, nor compatibility after upgrades or\n"
            "   downgrades.\n\n"
            "3. Before every write the tool automatically creates a full backup and checks the file\n"
            "   count; it stops if they do not match. It also provides Restore History and Create\n"
            "   Restore Point. However, having a backup is not a guarantee that data can be recovered.\n"
            "   Keep multiple independent archives on different drives or network storage.\n\n"
            "4. Make sure you are authorized to handle the data involved. Any data loss, corruption,\n"
            "   service interruption or other consequence caused by using this tool is your own\n"
            "   responsibility; the author accepts no liability.\n\n"
            "5. This software is provided \"AS IS\", without warranty of any kind, express or implied.\n"
            "   If you do not agree with these terms, do not use it.\n\n"
            "If you agree, close this notice to continue. The Guide tab explains every scenario in detail."
        ),

        # Overview
        "ov.heading": "Microsoft Whiteboard Archive Manager",
        "ov.state.checking": "Checking…",
        "ov.btn.open_dir": "Open Archive Folder",
        "ov.btn.about": "About",
        "ov.btn.guide": "Guide",
        "ov.b1.desc": "Create a complete archive of current Whiteboard data.\n"
                      "Use before reinstall, migration or major changes.",
        "ov.b2.desc": "Restore Whiteboard data from an earlier archive.\n"
                      "A backup is created automatically before writing.",
        "ov.b3.desc": "Pack the latest archive into a migration file\non the Desktop.",
        "ov.b4.desc": "Verify a migration file, then write it to this PC.\n"
                      "Supports .mswbpack, .zip and archive folders.",
        "ov.b5.desc": "Restore data to a previous point in time.\n"
                      "A backup is created automatically before writing.",
        "ov.b6.desc": "Manually snapshot the current data.\n"
                      "Pick it later in ⑤ Restore History.",
        "ov.b7.desc": "Combine your current whiteboards with another archive: all whiteboards from both appear in the gallery, each with its own content.\nAfter merging you can write the result to Whiteboard right away (the current library is backed up first).",
        "ov.note1": "Note: Microsoft Whiteboard has no file-level import/export. This tool backs up "
                    "and migrates complete local stores. To move to another PC, use ③ Export Migration "
                    "Pack here and ④ Import Migration Pack on the target PC.",
        "ov.note2": "Since 2.6.0, archives can be merged: use the \"Merge Archives\" tab to combine "
                    "two independent Whiteboard libraries into one; the gallery then lists every "
                    "whiteboard from both sides and each opens with its own content (inputs untouched).",
        "ov.note3": "This is third-party software, not affiliated with Microsoft Corporation. "
                    "A backup is created before each write, but keep multiple independent archives. "
                    "See the disclaimer in About.",

        # State lines (shared by Overview and Guide)
        "state.data": "Local data: {n} store(s), {size} total",
        "state.nodata": "No local Whiteboard data found (app not launched yet, or uninstalled)",
        "state.lastbak": "Latest archive: {when} ({files} files, {size}) · {n} total",
        "state.nobak": "No archive yet. Run ① Save Archive first.",
        "state.rollbacks": "Restorable versions: {n}, latest {when} (⑤ Restore History)",
        "state.norollbacks": "Restorable versions: none (created before restore/import; ⑥ creates one manually)",
        "state.running": "App status: Microsoft Whiteboard is running (close it before write operations)",
        "state.notrunning": "App status: Microsoft Whiteboard is not running",
        "state.advice": "Suggestion: {text}",

        # Guide tab
        "guide.heading": "Usage Guide",
        "guide.subtitle": "Advice based on the current state of this PC, with step-by-step "
                          "instructions for every scenario.",
        "guide.state.title": "Current State & Advice",
        "guide.state.refresh": "Refresh Status",
        "guide.state.advice_head": "Suggested next step",
        "guide.state.quick": "Quick actions:",
        "guide.topics.title": "Scenario Guides",
        "guide.content.empty": "Select a scenario on the left to see detailed steps.",
        "guide.run_action": "Run this scenario's action: {name}",

        # Closing the app
        "close.title": "Microsoft Whiteboard is running",
        "close.msg": "Microsoft Whiteboard must be closed before writing data.\n\n"
                     "Close it now? Unsaved content will be lost.",
        "close.fail.title": "Cannot close the app",
        "close.fail.msg": "The app could not be closed completely. Close it manually and try again.",

        # Choosing an archive
        "choose.title": "Select an Archive",
        "choose.default_title": "Select an archive to restore",
        "choose.header": "{title} (newest first)",
        "choose.item": "{when}    {size}    {files} files",

        # Restore / Import
        "apply.label.restore": "Restore",
        "apply.label.import": "Import",
        "apply.confirm.title": "Confirm {label}",
        "apply.confirm.msg": "The following archive will replace the local data:\n\n{path}\n\n"
                             "Existing data will be replaced. A backup is created automatically "
                             "before replacing and can be restored with ⑤ Restore History. Continue?",
        "apply.verify_failed": "Archive verification failed ({n} issue(s), e.g. {kind}: {rel}). Aborted.",
        "apply.done.title.restore": "Restore Complete",
        "apply.done.title.import": "Import Complete",
        "apply.done.line": "{dest}\n  {files} files, verified {ok} match / {bad} mismatch",
        "apply.done.msg": "{lines}\n\nStart Microsoft Whiteboard to check the result. "
                          "If it is not as expected, use ⑤ Restore History.",
        "apply.run.restore": "Restoring",
        "apply.run.import": "Importing",
        "list.sep": ", ",
        "guide.advice.line": "▶ {title}: {body}",

        # ① Save Archive
        "bak.run": "Creating archive",
        "bak.dlg.title": "Archive Created",
        "bak.log.done": "✓ Archive: {arc} ({files} files, {size})",
        "bak.dlg.first_problem": "\nFirst issue: {kind} {rel}",
        "bak.dlg.msg": "Archive created:\n\n{arc}\n\n{files} files, {size}\n"
                       "Verification: OK {ok}, mismatch {bad}, missing {missing}{extra}\n\n{verdict}",
        "bak.dlg.verdict_ok": "Archive verification passed. It is ready to use.",
        "bak.dlg.verdict_bad": "Archive verification failed. Do not use this archive. "
                               "Run \"Save Archive\" again; if it still fails, report the "
                               "details above on the project's Issues page.",
        "bak.dlg.ask_open": "{msg}\n\nOpen the archive folder?",

        # ② Restore Archive
        "restore.no_archive.title": "No archive available",
        "restore.no_archive.msg": "Run ① Save Archive first.",

        # ③ Export Migration Pack
        "pack.run": "Packing",
        "pack.dlg.title": "Migration Pack Exported",
        "pack.dlg.msg": "File path:\n{path}\n\nSize: {size}\n\n"
                        "On the target PC, run this tool and use ④ Import Migration Pack.",

        # ④ Import Migration Pack
        "import.choose.title": "Choose Import Source",
        "import.choose.msg": "Yes: choose a migration file (.mswbpack / .zip)\n"
                             "No: choose an archive folder\n"
                             "Cancel: stop",
        "import.dlg.file_title": "Select a migration file",
        "import.dlg.dir_title": "Select an archive folder (must contain index.json)",
        "import.ft.mswbpack": "Whiteboard archive",
        "import.ft.zip": "Zip archive",
        "import.ft.all": "All files",

        # ⑤ Restore History
        "rb.dialog.title": "Restore History",
        "rb.dialog.header": "A backup is created automatically before every write operation.\n"
                            "Sorted newest first — choose a point in time to restore.",
        "rb.dialog.item": "{when}{manual}    {stores} store(s)  {files} files  {size}",
        "rb.dialog.manual": " (manual restore point)",
        "rb.btn.restore": "Restore",
        "rb.none.title": "No previous versions",
        "rb.none.msg": "Backups are only created automatically before write operations "
                       "(② Restore, ④ Import).\n\nNo such records exist on this PC.\n"
                       "To create one now, use ① Save Archive or ⑥ Create Restore Point.",
        "rb.confirm.title": "Confirm Restore",
        "rb.confirm.msg": "Local data will be restored to the state of {when}.\n\n"
                          "· Current data is backed up first, so you can restore again later\n"
                          "· Only the app's local data is changed; archives in \"Documents\\MSWB-存档\" "
                          "are untouched",
        "rb.done.line": "{dest}\n  {files} files, verified {ok} match / {bad} mismatch",
        "rb.done.title": "Restore Complete",
        "rb.done.title_bad": "Restore Complete (some files failed verification)",
        "rb.done.msg": "{lines}\n\nStart Microsoft Whiteboard to check the result. "
                       "For another version, run ⑤ again.",
        "rb.run": "Restoring",

        # ⑥ Create Restore Point
        "mark.running.msg": "The app may still be writing data while running, so this restore point "
                            "could be incomplete.\nClose the app first.\n\nContinue anyway?",
        "mark.done.title": "Restore Point Created",
        "mark.done.msg": "Created: {stores} store(s), {files} files in total, {size}.\n\n"
                         "To restore: ⑤ Restore History → select \"{when} (manual restore point)\"\n"
                         "(Restore points live in the LocalState folder, on the same drive as current data.)",
        "mark.run": "Creating restore point",

        # Compatibility Check
        "doctor.run": "Checking compatibility",
        "doctor.title": "Compatibility Check",
        "doctor.store.files": "  Files: {files} (ldb {ldb}), {size}",
        "doctor.store.keys": "  Keys: {keys}, comparator: {comp}",
        "doctor.store.comp_unknown": "not detected",
        "doctor.store.log": "  Log {log}: {recs} record(s), {state}",
        "doctor.store.log_clean": "log intact",
        "doctor.store.log_trunc": "log tail incomplete (truncated records ignored per LevelDB rules)",
        "doctor.store.nolog": "  Log: none (backup and restore are not affected)",
        "doctor.versions": "App version: {vers}\nVerified versions: {tested}\n\n{lines}\n\n{body}",
        "doctor.versions_unknown": "unknown",
        "doctor.warnings_head": "Notes ({n}):\n\n{body}",
        "doctor.warning_line": "· {w}",
        "doctor.all_ok": "All checks passed.",
        "doctor.nodata": "(No Whiteboard data detected)",

        # About
        "about.title": "About",

        # Advanced · Backup & Restore
        "adv.backup.title": "Local Data Sources",
        "adv.backup.hint": "The app's local data (LevelDB stores + image assets) and .whiteboard "
                           "files found on disk.",
        "adv.backup.col.kind": "Type",
        "adv.backup.col.name": "Name",
        "adv.backup.col.size": "Size",
        "adv.backup.col.path": "Path",
        "adv.backup.kind.store": "Local store",
        "adv.backup.kind.board": "Whiteboard file",
        "adv.backup.btn.rescan": "Rescan",
        "adv.backup.chk.zip": "Also create a zip",
        "adv.backup.btn.pickdir": "Choose backup folder…",
        "adv.backup.btn.backup": "Back up now",
        "adv.backup.sec.restore": "Restore / Verify",
        "adv.backup.hint.restore": "Select an archive folder or zip file, verify its integrity, "
                                   "then restore it to this PC.",
        "adv.backup.btn.verify": "Verify",
        "adv.backup.btn.restore": "Restore",
        "adv.backup.dlg.pickdir": "Choose backup folder",
        "adv.backup.dlg.pickarchive": "Select an archive",
        "adv.backup.ft.zip": "Archive zip",
        "adv.backup.ft.manifest": "manifest inside a folder",
        "adv.backup.ft.all": "All files",
        "adv.backup.done.log1": "✓ Backup complete: {arc}",
        "adv.backup.done.log2": "  {files} files, {size}",
        "adv.backup.done.log3": "  Zip: {z}",
        "adv.backup.done.title": "Archive Created",
        "adv.backup.done.msg": "Archive location:\n{arc}\n\nOpen this folder?",
        "adv.backup.run": "Backing up (may take a while for large data)",
        "adv.backup.tip.empty": "Select an archive folder or zip file first.",
        "adv.backup.verify.line": "{entries} entries, {size} total\nOK {ok} · Mismatch {bad} · Missing {missing}",
        "adv.backup.verify.title": "Verification Result",
        "adv.backup.verify.bad": "{msg}\n\nThere are problems — see the log for details.",
        "adv.backup.verify.ok": "{msg}\n\nVerification passed. The archive is intact.",
        "adv.backup.run.verify": "Verifying (computing SHA-256 for each file)",
        "adv.backup.confirm.title": "Confirm Restore",
        "adv.backup.confirm.msg": "Restoring overwrites the local stores of Microsoft Whiteboard "
                                  "with the data in the backup.\n\n"
                                  "· Exit Microsoft Whiteboard completely first (including the tray icon)\n"
                                  "· Existing data is saved as .pre-restore-<timestamp> first\n\nContinue?",
        "adv.backup.restore.log": "✓ {store} → {dest} ({files} files)",
        "adv.backup.restore.done_title": "Restore Complete",
        "adv.backup.restore.done_title_bad": "Restore Complete (some files failed verification)",
        "adv.backup.restore.done.msg": "{lines}\n\nRestored. If the app still shows old content, exit it "
                                       "completely and start it again; if the result is not as expected, "
                                       "use ⑤ Restore History.",
        "adv.backup.restore.run": "Restoring",
        "status.found": "Found {stores} local store(s), {files} whiteboard file(s)",
        "status.found.skipped": " ({n} .zclboard file(s) skipped)",

        # Advanced · Local Store
        "adv.store.head": "Inspect the Whiteboard local store (read-only)",
        "adv.store.hint": "The local store is a LevelDB database: key-value records plus image files. "
                          "This tab only reads the store; it does not depend on Microsoft "
                          "components and never modifies the store.",
        "adv.store.label.dir": "Store folder:",
        "adv.store.btn.refresh": "Refresh",
        "adv.store.btn.browse": "Browse…",
        "adv.store.btn.stats": "Statistics only",
        "adv.store.btn.dump": "Export (key-values + texts + image assets)",
        "adv.store.btn.opendir": "Open export folder",
        "adv.store.dlg.pick": "Select a SURFACE-* local store folder",
        "adv.store.invalid": "Select a valid store folder.",
        "adv.store.stats.head": "Store folder: {path}\nKeys: {keys}\nTotal value bytes: {size}\n\n"
                                "Top 10 largest records:",
        "adv.store.stats.line": "  {size}  key={key}",
        "adv.store.run.stats": "Reading LevelDB",
        "adv.store.dump.title": "Export Complete",
        "adv.store.dump.msg": "Exported to:\n{out}\n\n{keys} keys, {texts} text items, "
                              "{assets} image assets.",
        "adv.store.run.dump": "Exporting local store (may contain many keys)",
        "adv.store.open.none": "Nothing has been exported yet, or the folder no longer exists.",

        # Advanced · Whiteboard Files
        "adv.file.head": "Open a .whiteboard file",
        "adv.file.hint": "Microsoft Whiteboard has no file-level import/export interface, so .whiteboard "
                         "files on disk must be identified first. The tool classifies them by structure "
                         "as native container, home-made synthetic, empty shell or corrupt.",
        "adv.file.btn.check": "Identify format",
        "adv.file.btn.info": "Structure details",
        "adv.file.btn.export": "Export all (JSON / report / SVG)",
        "adv.file.btn.preview": "Render preview",
        "adv.file.btn.rebuild": "Rebuild .whiteboard",
        "adv.file.dlg.pick": "Select a whiteboard file",
        "adv.file.dlg.save": "Save as",
        "adv.file.ft.board": "Microsoft Whiteboard",
        "adv.file.invalid": "Select a valid whiteboard file.",
        "adv.file.check.result": "Verdict: {verdict}\n\n{evidence}",
        "adv.file.check.texts": "\nText: {texts}",
        "adv.file.check.synth": "\nMeaning: the structure is valid, but the canvas objects are not "
                                "native objects exported by the app; the official app cannot read "
                                "their geometry.",
        "adv.file.log.check": "Identified {name} → {verdict}",
        "adv.file.export.title": "Export Complete",
        "adv.file.export.log": "✓ Exported {n} file(s) to {out}",
        "adv.file.export.msg": "Exported {n} file(s) to:\n{out}\n\nOpen this folder?",
        "adv.file.run.export": "Exporting",
        "adv.file.preview.empty": "This file has no renderable geometry.",
        "adv.file.preview.dlg": "Preview",
        "adv.file.run.preview": "Generating preview",
        "adv.file.rebuild.only": "Only .whiteboard files can be rebuilt.",
        "adv.file.rebuild.title": "Rebuild Complete",
        "adv.file.rebuild.msg": "{out}\n\nRound-trip consistency: {state}",
        "adv.file.rebuild.ok": "passed (no content lost)",
        "adv.file.rebuild.bad": "mismatch (report the details on the project's Issues page)",
        "adv.file.rebuild.run": "Rebuilding",

        # Advanced · Migration Pack
        "adv.conv.head": "Migration pack: move whiteboard state from one device to another",
        "adv.conv.hint": "The app has no export/import entry, so a complete store snapshot is packed "
                         "as .mswbpack. For a new PC, reinstall or new drive: verify the unpacked "
                         "content first, then write it back.",
        "adv.conv.box1": "① Pack (source device)",
        "adv.conv.box2": "② Unpack (target device)",
        "adv.conv.label.arc": "Archive folder/zip:",
        "adv.conv.label.pack": "Migration pack:",
        "adv.conv.btn.usearc": "Use backup selected above",
        "adv.conv.btn.pack": "Pack as .mswbpack…",
        "adv.conv.tip.pack": "The pack carries per-file SHA-256 for cross-device verification",
        "adv.conv.btn.unpack": "Unpack & verify…",
        "adv.conv.tip.unpack": "Every file is compared by SHA-256 after unpacking; restore only if all pass",
        "adv.conv.tip": "Cross-device migration steps:\n"
                        "1. Source PC: back up and export a .mswbpack, then copy it to removable "
                        "storage or a network location.\n"
                        "2. Target PC: start Microsoft Whiteboard once to create its local data folder, "
                        "then close it completely.\n"
                        "3. Target PC: unpack and verify the pack; once it shows \"OK N / mismatch 0 / "
                        "missing 0\", restore it on the restore page.\n"
                        "4. Start Microsoft Whiteboard again to confirm. Existing data is saved as "
                        ".pre-restore-<timestamp> before writing.\n\n"
                        "Note: this tool works on local data only; cloud content is not involved.",
        "adv.conv.dlg.pickarc": "Select a backup (zip or manifest.json)",
        "adv.conv.ft.man": "manifest.json",
        "adv.conv.dlg.pickpack": "Select a migration pack",
        "adv.conv.ft.pack": "Migration pack",
        "adv.conv.dlg.savepack": "Save migration pack",
        "adv.conv.tip.arc_empty": "Select an archive folder or zip file first.",
        "adv.conv.done.log": "✓ Migration pack: {path} ({size})",
        "adv.conv.done.title": "Pack Complete",
        "adv.conv.run.pack": "Packing",
        "adv.conv.tip.pack_empty": "Select a .mswbpack file first.",
        "adv.conv.unpack.bad_title": "Verification Failed",
        "adv.conv.unpack.bad_msg": "OK {ok} · Mismatch {bad} · Missing {missing}\n\n"
                                   "The migration pack is incomplete. The unpacked content has been "
                                   "removed; do not use it for restore.",
        "adv.conv.unpack.ok_title": "Verification Passed",
        "adv.conv.unpack.ok_msg": "Unpacked to: {root}\n\nOK {ok} · Mismatch {bad} · Missing {missing}\n\n"
                                  "Use this folder to restore on the Overview tab or the "
                                  "Advanced · Backup & Restore tab.",
        "adv.conv.run.unpack": "Unpacking and verifying",

        # Progress stages (progress bar text)
        "prog.stage.prepare": "Preparing…",
        "prog.stage.copy": "Copying files {i}/{n}",
        "prog.stage.zip": "Compressing archive {i}/{n}",
        "prog.stage.unzip": "Extracting files {i}/{n}",
        "prog.stage.verify": "Verifying files {i}/{n}",
        "prog.stage.write": "Writing files {i}/{n}",
        "prog.stage.recheck": "Re-checking files {i}/{n}",
        "prog.stage.savepoint": "Backing up current data {i}/{n}",
        "prog.stage.pack": "Packing files {i}/{n}",
        "prog.stage.read": "Reading local store {i}/{n}",
        "prog.stage.dump": "Exporting data {i}/{n}",
        "prog.stage.analyze": "Analyzing whiteboard file…",
        "prog.stage.check": "Checking compatibility {i}/{n}",
        "prog.stage.done": "Done",
        "prog.status": "{label} · {stage} ({pct}%)",
        "prog.percent": "{pct}%",

        # Auto backup & retention
        "auto.row": "Auto backup: {status}",
        "auto.status.off": "Off",
        "auto.status.keep": "{period} · keep latest {keep} archives",
        "auto.status.unlimited": "{period} · unlimited archives",
        "auto.period.daily": "Daily at {time}",
        "auto.period.days": "Every {days} days at {time}",
        "auto.period.weekly": "Every {weekday} at {time}",
        "auto.period.weeks": "Every {weeks} weeks on {weekday} at {time}",
        "auto.period.monthly": "Monthly on day {day} at {time}",
        "auto.period.months": "Every {months} months on day {day} at {time}",
        "auto.weekday.MON": "Monday",
        "auto.weekday.TUE": "Tuesday",
        "auto.weekday.WED": "Wednesday",
        "auto.weekday.THU": "Thursday",
        "auto.weekday.FRI": "Friday",
        "auto.weekday.SAT": "Saturday",
        "auto.weekday.SUN": "Sunday",
        "auto.status.task_missing": " (scheduled task not registered)",
        "auto.last": "Last auto backup: {when}",
        "auto.last.never": "Never",
        "auto.btn.settings": "Auto Backup Settings…",
        "auto.dlg.title": "Auto Backup & Retention",
        "auto.dlg.enable": "Enable scheduled auto backup (Windows Task Scheduler)",
        "auto.dlg.mode": "Frequency",
        "auto.dlg.mode.daily": "Daily: every",
        "auto.dlg.days": "day(s)",
        "auto.dlg.mode.weekly": "Weekly: every",
        "auto.dlg.weeks": "week(s) on",
        "auto.dlg.mode.monthly": "Monthly: every",
        "auto.dlg.months": "month(s) on day",
        "auto.dlg.month_day": "of the month",
        "auto.dlg.at": "Run at (HH:MM)",
        "auto.dlg.keep": "Max archives to keep (0 = unlimited)",
        "auto.dlg.keep.hint": "After every backup (manual or scheduled), the oldest archives beyond "
                              "this limit (folder and matching zip) are removed automatically.",
        "auto.dlg.task": "Scheduled task: {state}",
        "auto.task.on": "Registered",
        "auto.task.off": "Not registered",
        "auto.dlg.note": "Scheduled backups run in the background via Windows Task Scheduler: even "
                         "when this window is closed, the program is invoked on schedule to back up "
                         "and apply the retention limit. Monthly mode supports days 1–28 only "
                         "(so the day exists in every month). The tool never goes online.",
        "auto.dlg.save": "Save & Apply",
        "auto.dlg.valid.time": "Time must be HH:MM (00:00–23:59).",
        "auto.dlg.valid.keep": "Keep count must be an integer from 0 to 999 (0 = unlimited).",
        "auto.dlg.valid.days": "Days must be an integer from 1 to 365.",
        "auto.dlg.valid.weeks": "Weeks must be an integer from 1 to 52.",
        "auto.dlg.valid.months": "Months must be an integer from 1 to 12.",
        "auto.dlg.valid.month_day": "Day of month must be an integer from 1 to 28 "
                                    "(so it exists in every month).",
        "auto.dlg.saved.title": "Auto Backup Settings Saved",
        "auto.dlg.saved.msg": "{status}\nScheduled task: {task}\nLast auto backup: {last}",
        "auto.dlg.sched_fail": "Settings were saved, but registering the Windows scheduled task "
                               "failed://n{err}//n//nScheduled auto backup is not active yet; check Task "
                               "Scheduler or your permissions.",
        "auto.dlg.task_del_fail": "Settings were saved, but removing the old scheduled task failed://n{err}",

        # Classification labels (list tags)
        "verdict.native": "Whiteboard · native",
        "verdict.synthetic": "Whiteboard · synthetic",
        "verdict.container-only": "Whiteboard · shell",
        "verdict.corrupt": "Whiteboard · corrupt",
        "verdict.not-fluid": "Whiteboard · not container",

        # Merge archives
        "tab.merge": "Merge Archives",
        "merge.heading": "Merge two archives into one library",
        "merge.hint": "Combine two independently used archives (for example the Whiteboard library from two PCs) into one: the merged library lists all whiteboards from both sides in the Microsoft Whiteboard gallery, each keeping its own content (ink, text, ...) and opening normally. Neither input archive is modified.",
        "merge.box": "Choose the two archives and an output location",
        "merge.label.a": "Archive A (base):",
        "merge.label.b": "Archive B (to merge in):",
        "merge.label.out": "Output to:",
        "merge.btn.dir": "Folder…",
        "merge.btn.zip": "Zip/Pack…",
        "merge.btn.run": "Start Merge",
        "merge.btn.apply": "Write to Whiteboard…",
        "merge.btn.open": "Open Output Folder",
        "merge.dlg.dir": "Choose an archive folder (a backup archive folder, or the SURFACE-159.50 store folder)",
        "merge.dlg.zip": "Choose an archive zip (.zip / .mswbpack) or the archive's manifest.json",
        "merge.dlg.out": "Choose an output location (the merged library is written here)",
        "merge.ft.zip": "Archive zip / migration pack",
        "merge.ft.man": "manifest.json (archive manifest)",
        "merge.tip.empty": "Choose Archive A and Archive B first (a folder or a zip for each).",
        "merge.tip.same": "Archive A and Archive B point to the same location; nothing to merge.",
        "merge.tip.need_out": "Run a merge first (the output location must contain a merged library).",
        "merge.run": "Merging archives",
        "merge.done.title": "Merge complete",
        "merge.done.msg": "The merged library has been created:\n{path}\n\nGallery cards: {cards}\nRemapped objects: {remapped} (0 for a same-origin in-place revival merge)\n\nNeither input archive was modified. Once Whiteboard is closed, click \"Write to Whiteboard…\" to apply it.",
        "merge.done.log": "✓ Merge complete: {path} (gallery cards {cards}, remapped objects {remapped})",
        "merge.res": "Merged library: {path} (gallery cards {cards}, remapped objects {remapped}, {puts} keys written)",
        "merge.note": "Notes:\n· An archive can be a backup archive folder/zip created by this tool, a migration pack (.mswbpack), or a SURFACE-159.50 store folder directly.\n· Both archives should use the same layout generation (current 20.11214.x); if one uses the older layout left by an earlier version (e.g. an archive saved under 52.x), the merge stops with a message and nothing is damaged — open that old library once in the installed Whiteboard, create or edit a whiteboard (the app upgrades it automatically), save it, then merge again.\n· Merging only creates a new library and never touches the inputs; \"Write to Whiteboard\" backs up the current library first (.pre-restore-<timestamp>), so you can always roll back.\n· After writing, quit and reopen Microsoft Whiteboard to see the result.",
        "merge.apply.title": "Write to Whiteboard",
        "merge.apply.msg": "This will replace the local Whiteboard library with the merged one:\n{path}\n\nThe current library is saved as a backup first (rollback possible). Continue?",
        "merge.apply.run": "Writing to Whiteboard",
        "merge.apply.ok_title": "Written",
        "merge.apply.ok_msg": "The merged library has been written:\n{dest}\n({files} files)\n\nQuit and reopen Microsoft Whiteboard; the gallery should list all whiteboards from both sides.",
        "merge.q.no_store.title": "No Whiteboard data found",
        "merge.q.no_store.msg": "No local Microsoft Whiteboard data was found on this PC. Start Whiteboard once, or use the \"Merge Archives\" tab to pick two archives manually.",
        "merge.q.pick.title": "Merge Two Archives",
        "merge.q.pick.msg": "Your current Whiteboard data will be the base, and the whiteboards of another archive will be merged into it.\n\nWhere is the other archive?\n· Yes: an archive zip (.zip / .mswbpack)\n· No: an archive folder (backup archive folder, or SURFACE-159.50 under LocalState)\n· Cancel: exit",
        "merge.q.dlg.file": "Choose the other archive (zip / .mswbpack / manifest.json)",
        "merge.q.dlg.dir": "Choose the other archive folder (backup archive folder or store folder)",
        "merge.q.confirm.title": "Confirm merge",
        "merge.q.confirm.msg": "This archive will be merged into your current Whiteboard data://n{extra}//n//nNeither archive is modified; merging only creates a new library. Continue?",
        "merge.q.log.base": "Base (snapshot of current Whiteboard data): {path}",
        "merge.q.apply.title": "Merge complete",
        "merge.q.apply.msg": "Merge complete: {cards} gallery cards.\n\nWrite the result to Whiteboard now?\n· Yes: closes Whiteboard → backs up the current library → writes the merged library (reopen Whiteboard to see all whiteboards)\n· No: skip for now; the merged library is kept at://n{path}//n(you can write it later with \"Write to Whiteboard…\" on the Merge Archives tab)",
    },
}

# =============================================================================
# 状态行、建议与诊断
# =============================================================================
STALE_SECONDS = 7 * 86400

ADVICE = {
    "zh-CN": {
        "no_data_no_backup": [
            ("未检测到本机白板数据",
             "请安装并启动一次 Microsoft Whiteboard，完成初始化后完全退出，然后点击「刷新状态」。"
             "如果刚刚重装过应用，也可以直接执行「④ 导入迁移包」。", "refresh"),
        ],
        "no_data_has_backup": [
            ("本机暂无白板数据，但已有存档",
             "先把存档写回本机：安装并启动一次 Microsoft Whiteboard 后完全退出，再执行「② 还原存档」。"
             "如果是跨电脑迁移，请在目标电脑执行「④ 导入迁移包」。", "import"),
        ],
        "data_no_backup": [
            ("尚未创建任何存档",
             "建议立即执行「① 保存存档」，为当前白板数据建立第一份完整备份。", "backup"),
        ],
        "stale_backup": [
            ("最近一次存档已超过 7 天",
             "数据可能已有变化，建议执行「① 保存存档」更新备份；重大变更前可先「⑥ 创建还原点」。", "backup"),
        ],
        "ready": [
            ("数据与存档状态正常",
             "日常修改后记得再次「① 保存存档」。需要换电脑时：源设备「③ 导出迁移包」→ "
             "目标设备「④ 导入迁移包」。", None),
        ],
    },
    "en": {
        "no_data_no_backup": [
            ("No local Whiteboard data detected",
             "Install Microsoft Whiteboard and start it once, then exit it completely and click "
             "\"Refresh Status\". If you just reinstalled the app, you can also run "
             "\"④ Import Migration Pack\" directly.", "refresh"),
        ],
        "no_data_has_backup": [
            ("No local data, but archives already exist",
             "To write an archive back: install Microsoft Whiteboard, start it once, exit it, then "
             "run \"② Restore Archive\". For migration to another PC, run \"④ Import Migration Pack\" "
             "on the target PC.", "import"),
        ],
        "data_no_backup": [
            ("No archive created yet",
             "Run \"① Save Archive\" now to create the first complete backup of your Whiteboard data.",
             "backup"),
        ],
        "stale_backup": [
            ("The latest archive is over 7 days old",
             "Your data may have changed. Run \"① Save Archive\" to refresh the backup; before a major "
             "change, create \"⑥ Create Restore Point\" first.", "backup"),
        ],
        "ready": [
            ("Data and archives look healthy",
             "After routine edits, remember to run \"① Save Archive\" again. Moving to a new PC: "
             "\"③ Export Migration Pack\" on the source PC → \"④ Import Migration Pack\" on the target.",
             None),
        ],
    },
}

FLAG_ADVICE = {
    "zh-CN": {
        "running": [
            ("应用正在运行",
             "写入类操作（② 还原、④ 导入、⑤ 恢复历史版本）前需完全退出 Microsoft Whiteboard；"
             "工具会在执行前提示并询问是否关闭，未保存的内容将丢失。", None),
        ],
    },
    "en": {
        "running": [
            ("The app is running",
             "Exit Microsoft Whiteboard completely before write operations (② Restore, ④ Import, "
             "⑤ Restore History). The tool will prompt you and offer to close it; unsaved content "
             "will be lost.", None),
        ],
    },
}


def state_lines(facts):
    """根据本机状态返回状态行（当前语言）。"""
    lines = []
    n = int(facts.get("store_count") or 0)
    if n:
        lines.append(T("state.data", n=n, size=facts.get("store_size_text") or "0 B"))
    else:
        lines.append(T("state.nodata"))
    b = int(facts.get("backup_count") or 0)
    if b:
        lines.append(T("state.lastbak", when=facts.get("last_backup_when") or "",
                       files=facts.get("last_backup_files", 0),
                       size=facts.get("last_backup_size_text") or "0 B", n=b))
    else:
        lines.append(T("state.nobak"))
    rb = int(facts.get("rollback_count") or 0)
    if rb:
        lines.append(T("state.rollbacks", n=rb, when=facts.get("last_rollback_when") or ""))
    else:
        lines.append(T("state.norollbacks"))
    lines.append(T("state.running") if facts.get("running") else T("state.notrunning"))
    return lines


def diagnose(facts):
    """根据本机状态给出状态码、标记与建议下一步。facts 字段全部可缺省。"""
    stores = int(facts.get("store_count") or 0)
    backups = int(facts.get("backup_count") or 0)
    running = bool(facts.get("running"))
    last_ts = facts.get("last_backup_ts") or 0
    now = facts.get("now") or time.time()
    stale = bool(backups and last_ts and (now - float(last_ts)) > STALE_SECONDS)
    if stores == 0:
        code = "no_data_has_backup" if backups else "no_data_no_backup"
    elif backups == 0:
        code = "data_no_backup"
    elif stale:
        code = "stale_backup"
    else:
        code = "ready"
    flags = ["running"] if running else []
    lang = LANG if LANG in ADVICE else DEFAULT_LANG
    advice = [{"title": t, "body": b, "action": a}
              for t, b, a in ADVICE[lang].get(code, [])]
    for fl in flags:
        for t, b, a in FLAG_ADVICE[lang].get(fl, []):
            advice.append({"title": t, "body": b, "action": a})
    return {"code": code, "flags": flags, "stale": stale, "advice": advice,
            "lines": state_lines(facts)}


WEEKDAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")


def _int_between(v, lo, hi, default):
    try:
        n = int(v)
        if lo <= n <= hi:
            return n
    except (TypeError, ValueError):
        pass
    return default


def auto_status_text(settings, task_registered=True):
    """自动备份设置的摘要文字（不含计划任务缺失提示）。"""
    s = settings or {}
    if not s.get("auto_enabled"):
        return T("auto.status.off")
    keep = _int_between(s.get("keep_max"), 0, 999, 0)
    mode = s.get("schedule_mode")
    if mode not in ("daily", "weekly", "monthly"):
        mode = "daily"
    t = s.get("schedule_time") or "12:00"
    if mode == "weekly":
        code = s.get("weekday") if s.get("weekday") in WEEKDAYS else "MON"
        wd = T("auto.weekday." + code)
        weeks = _int_between(s.get("interval_weeks"), 1, 52, 1)
        if weeks == 1:
            period = T("auto.period.weekly", weekday=wd, time=t)
        else:
            period = T("auto.period.weeks", weeks=weeks, weekday=wd, time=t)
    elif mode == "monthly":
        months = _int_between(s.get("interval_months"), 1, 12, 1)
        day = _int_between(s.get("month_day"), 1, 28, 1)
        key = "auto.period.monthly" if months == 1 else "auto.period.months"
        period = T(key, months=months, day=day, time=t)
    else:
        days = _int_between(s.get("interval_days"), 1, 365, 1)
        if days == 1:
            period = T("auto.period.daily", time=t)
        else:
            period = T("auto.period.days", days=days, time=t)
    key = "auto.status.keep" if keep > 0 else "auto.status.unlimited"
    return T(key, period=period, keep=keep)


def auto_row_text(settings, task_registered=True):
    """概览页「自动备份：…」整行文字；已启用但计划任务缺失时附加提示。"""
    s = settings or {}
    status = auto_status_text(s, task_registered)
    if s.get("auto_enabled") and not task_registered:
        status += T("auto.status.task_missing")
    return T("auto.row", status=status)


def disclaimer_text():
    return T("disclaimer.body")


# =============================================================================
# 关于本工具
# =============================================================================
ABOUT = {
    "zh-CN": r"""MSWB 存档工具 v{version}
Microsoft Whiteboard 本地数据备份与迁移工具

一、概述
   本工具用于 Microsoft Whiteboard（Windows 桌面版）本地数据的备份、还原与跨设备迁移。
   该应用未提供文件级导入/导出功能，因此本工具以整库快照方式工作：将应用数据目录
   完整复制为存档，或将存档完整写回应用数据目录。

二、功能
   ① 保存存档      将当前白板数据完整复制为存档，默认位置：文档\MSWB-存档。
   ② 还原存档      从历史存档恢复数据；写入前自动创建备份。
   ③ 导出迁移包    将最近一次存档打包为 .mswbpack，输出至桌面。
   ④ 导入迁移包    校验迁移文件后写入本机；支持 .mswbpack、.zip 及存档目录。
   ⑤ 恢复历史版本  将数据恢复至指定历史状态；该操作本身亦创建备份。
   ⑥ 创建还原点    手动记录当前数据状态，可在 ⑤ 中选择恢复。
   ⑦ 融合两份存档  把当前白板与另一份存档并成一份；两份存档里的白板都会出现在图库，内容各自保留（也可在「融合存档」页分别选择两份存档并单独生成新库）。

   每个功能对应一个场景的详细步骤，请查看界面中的「使用指引」页。

三、功能范围与限制
   1. 不支持单块白板的导出或导入。应用未开放该接口，数据以整库为单位。
   2. 融合两份存档（2.6.0 起）要求两份存档来自同一白板版本（20.11214.x）；两边都对
      同一块底板做过不同修改时，以底库存档（A）为准，不逐对象合并同一块板的编辑。
   3. .whiteboard 文件仅用于结构分析与格式甄别，不导入应用。该格式由网页版白板使用，
      桌面版不读取。
   4. 不将 SVG 转换为可编辑墨迹。可通过 svg 命令导出为高分辨率 PNG，
      再经应用内「插入 → 图片」使用。

四、使用要求
   1. 数据目录：%LOCALAPPDATA%\Packages\ 下 Microsoft.Whiteboard 与
      Microsoft.Whiteboard.Optimized 两个包的 LocalState\SURFACE-*.50 子目录。
      本工具对这些目录整体复制或替换。
   2. 写入前须完全退出 Microsoft Whiteboard，否则数据可能被占用或覆盖。
   3. 自动备份与还原点占用与原始数据相当的磁盘空间。

五、兼容性
   已验证版本：20.11214.5532.0、52.10201.5809.0。两者数据目录结构与存储格式一致，
   跨版本迁移与还原均已实测通过。应用升级后，建议先执行「兼容性检查」。

六、界面语言
   界面与使用指引支持简体中文与 English，可在窗口右上角切换；未选择时跟随系统语言。
   首次启动展示免责声明，确认后不再提示。

七、免责声明
   本工具为第三方开源软件，与 Microsoft Corporation 无关联，未获其授权或认可。
   Microsoft Whiteboard 为 Microsoft Corporation 的商标。
   工具直接替换应用数据目录，Microsoft 不保证其接受第三方写入的数据。
   写入前自动创建备份并提供还原机制，但不构成数据安全的保证。
   本软件按“原样”提供，不附任何明示或暗示担保；使用风险由使用者自行承担。

八、其他
   .zclboard 为另一款白板应用（本工具作者开发，支持 SVG 可编辑回环）的存档格式，
   与本工具无关，不读取、不备份、不转换。

九、命令行（可选）
   图形界面的功能也可通过命令行完成，适合批量或定时使用：
     mswb scan | backup | verify | restore | rollback | mark | pack | unpack |
          dump | info | export | build | check | svg | selftest | doctor
""",
    "en": r"""MSWB Archive Tool v{version}
Local data backup and migration tool for Microsoft Whiteboard

1. Overview
   This tool backs up, restores and migrates the local data of Microsoft Whiteboard
   (Windows desktop edition). The app has no file-level import/export interface, so the
   tool works with complete store snapshots: it copies the app's data folders into an
   archive, or writes an archive back to the app's data folders.

2. Features
   ① Save Archive          Copy current Whiteboard data into an archive (default: Documents\MSWB-存档).
   ② Restore Archive       Restore data from a previous archive; a backup is created first.
   ③ Export Migration Pack Pack the latest archive into a .mswbpack file on the Desktop.
   ④ Import Migration Pack Verify a migration file (.mswbpack, .zip or archive folder) and write it here.
   ⑤ Restore History       Restore data to a previous point in time; this also backs up first.
   ⑥ Create Restore Point  Manually snapshot current data; restore it later in ⑤.
   ⑦ Merge Two Archives    Combine your current whiteboards with another archive; all whiteboards from both appear in the gallery with their own content (or use the "Merge Archives" tab to pick both archives and only generate a new library).

   See the "Guide" tab for detailed step-by-step instructions for every scenario.

3. Scope and limits
   1. Single-whiteboard export/import is not supported. The app exposes no such interface;
      data is handled as a complete store.
   2. Merging two archives (since 2.6.0) requires both to come from the same Whiteboard version
      (20.11214.x). If both sides edited the same base whiteboard differently, Archive A (base)
      wins; per-object merging of edits to one whiteboard is not attempted.
   3. .whiteboard files are only analyzed and identified; they are never imported into the app.
      That format belongs to the web version of Whiteboard, which the desktop app does not read.
   4. SVG is not converted into editable ink. Use the svg command to render a high-resolution
      PNG, then insert it in the app via Insert → Picture.

4. Requirements
   1. Data folders: LocalState\SURFACE-*.50 inside %LOCALAPPDATA%\Packages\ for both the
      Microsoft.Whiteboard and Microsoft.Whiteboard.Optimized packages. The tool copies or
      replaces these folders as a whole.
   2. Exit Microsoft Whiteboard completely before writing; otherwise data may be locked or overwritten.
   3. Automatic backups and restore points use disk space comparable to the original data.

5. Compatibility
   Verified versions: 20.11214.5532.0 and 52.10201.5809.0. Both share the same data layout and
   storage format; cross-version migration and restore have been tested. Run "Compatibility Check"
   after an app upgrade.

6. Language
   The interface and the usage guide support 简体中文 and English. Switch the language at the
   top-right corner of the window; without a saved choice, the system language is used.
   The disclaimer is shown once on first launch.

7. Disclaimer
   This is third-party open-source software, not affiliated with, authorized by or endorsed by
   Microsoft Corporation. Microsoft Whiteboard is a trademark of Microsoft Corporation.
   The tool replaces the app's data folders directly; Microsoft does not guarantee that it accepts
   third-party writes. Automatic pre-write backups and restore mechanisms are provided, but they
   are not a guarantee of data safety. This software is provided "AS IS", without warranty of any
   kind; you use it at your own risk.

8. Other
   .zclboard belongs to a different whiteboard app (developed by the author of this tool; it
   supports an editable SVG round-trip). It is unrelated to this tool and is never read, backed
   up or converted.

9. Command line (optional)
   Every GUI feature is also available from the command line, handy for batch or scheduled use:
     mswb scan | backup | verify | restore | rollback | mark | pack | unpack |
          dump | info | export | build | check | svg | selftest | doctor
""",
}


def about_text(version):
    lang = LANG if LANG in ABOUT else DEFAULT_LANG
    return ABOUT[lang].format(version=version)


# =============================================================================
# 使用指引：按场景的详细步骤
# =============================================================================
GUIDE_ORDER = [
    ("start", None),
    ("backup", "backup"),
    ("restore", "restore"),
    ("rollback", "rollback"),
    ("mark", "mark"),
    ("auto", "auto"),
    ("pack", "pack"),
    ("import", "import"),
    ("merge", None),
    ("reinstall", None),
    ("upgrade", "doctor"),
    ("states", None),
    ("faq", None),
    ("limits", None),
]

GUIDE = {
    "zh-CN": {
        "start": {
            "title": "快速上手",
            "body": r"""## 一分钟了解
· 本工具主要做五件事：保存存档（备份）、还原存档、融合两份存档、导出 / 导入迁移包、恢复历史版本。
· 每次写入都会先自动备份当前数据，并逐个文件核对 SHA-256 校验值。
· 工具只操作本机 Microsoft Whiteboard 的本地数据，不改动云端内容，也不联网。

## 推荐流程
1. 启动一次 Microsoft Whiteboard，让它生成或打开数据，然后完全退出（任务栏托盘右键 → 退出）。
2. 打开本工具的「概览」页，确认状态显示"本机数据：N 个库"。
3. 点击「① 保存存档」，等待提示"存档校验通过"。这份存档就是你的安全底线。
4. 需要换电脑时：源设备「③ 导出迁移包」→ 目标设备「④ 导入迁移包」。
5. 操作结果不符预期时：点击「⑤ 恢复历史版本」，选择操作前的时间点。

## 写入前须知
⚠ 还原、导入、恢复历史版本前，工具会提示关闭 Microsoft Whiteboard；未保存的白板内容将丢失。
· 存档默认位于「文档\MSWB-存档」，建议定期复制到其他磁盘或云盘。
· 每次写入前的自动备份占用与数据量相当的磁盘空间；确认结果无误后可自行清理旧备份。

## 每个场景
在左侧「场景指引」中选择：日常备份、还原、恢复历史版本、创建还原点、导出迁移包、
导入迁移包（换电脑）、融合两份存档、重装/换机、升级/降级、状态排错、常见问题、功能边界。""",
        },
        "backup": {
            "title": "保存存档（日常备份）",
            "body": r"""## 什么时候用
· 首次使用，或很久没有备份时。
· 安装、卸载或重装 Microsoft Whiteboard 之前。
· 升级或降级应用版本之前。
· 升级 Windows、更换硬盘或重装系统之前。
· 准备把数据迁移到另一台电脑之前。

## 操作步骤
1. 在「概览」页点击「① 保存存档」。
2. 等待进度结束。工具会把本机所有白板本地库（主程序与 Optimized 包）以及找到的 .whiteboard 文件复制到存档目录，并生成清单（manifest.json、index.json）和 zip 压缩包。
3. 弹出"存档已创建"时，确认校验结果为"完好 N，不符 0，缺失 0"，并选择是否打开存档目录。
4. 可选：把存档文件夹或 zip 复制到 U 盘、移动硬盘或云盘，作为独立副本。

## 结果说明
· 存档位置：文档\MSWB-存档\MSWB-Backup-年月日-时分秒\（同名 .zip 为压缩副本）。
· 存档记录每个文件的大小、修改时间与 SHA-256；之后可在「高级 · 备份恢复」页选择存档点「校验」，或运行命令行 mswb.py verify。
· 校验不符或缺失：说明存档没有完整写出（磁盘已满、被安全软件拦截或源文件异常）。不要使用这份存档，请清理磁盘后重新「保存存档」；如仍失败，可将提示信息反馈到项目的 Issues 页面。

## 注意
· 保存存档只读取数据，不修改本机内容，应用运行时也可以执行；但为获得一致的数据快照，仍建议先完全退出应用。
· 默认只保存在「文档\MSWB-存档」，它与白板数据位于同一块磁盘；磁盘损坏时两者会一起丢失，请另存副本。""",
        },
        "restore": {
            "title": "还原存档（从存档恢复）",
            "body": r"""## 什么时候用
· 误删或误改白板内容，需要回到之前的状态。
· 重装应用、升级出错或数据异常，需要恢复一份已知完好的存档。
· 从其他位置拿到了一份本工具创建的存档，想写回本机。

## 操作前确认
· 存档必须完整：可在「高级 · 备份恢复」页选择存档后先点「校验」，结果应为"不符 0、缺失 0"。还原前工具也会自动校验并拒绝损坏的存档。
⚠ 完全退出 Microsoft Whiteboard（含托盘图标右键 → 退出）。应用运行时工具会询问是否立即关闭，未保存内容将丢失。

## 操作步骤
1. 在「概览」页点击「② 还原存档」，在列表中选择一个存档（按时间倒序，默认最新）。只有一个存档时直接进入确认。
   也可以在「高级 · 备份恢复」页的"恢复 / 校验"区域填写或浏览存档目录 / zip，再点击「恢复」。
2. 确认对话框会显示将使用的存档路径；点击「是」继续。
3. 等待完成。过程中工具会：
   · 先把本机当前数据另存为 <库名>.pre-restore-<时间戳>（自动备份）；
   · 用存档整库替换本机数据（目标库名跟随本机应用当前使用的库目录）；
   · 写入后按清单逐文件复核 SHA-256。
4. 完成后点击确定，启动 Microsoft Whiteboard 查看结果。

## 结果判读
· "复核 N 一致 / 0 不符"：写入成功。若应用仍显示旧内容，请完全退出应用后重新启动。
· 出现"不符"：磁盘文件被其他程序改动（常见于杀毒软件或同步盘）。存档本身没有问题，可关闭同步 / 防护后重试，或用「⑤ 恢复历史版本」退回操作前状态。
· 还原后应用内为空或内容缺失：应用没有采用这份缓存（多为版本差异或云端覆盖）。数据已写入，可用「⑤ 恢复历史版本」随时退回。""",
        },
        "rollback": {
            "title": "恢复历史版本（回退）",
            "body": r"""## 什么时候用
· 刚刚执行了还原或导入，但结果不符合预期。
· 想回到某次写入操作之前的状态。

## 历史版本从哪里来
· 每次写入（② 还原、④ 导入、⑤ 恢复本身）之前，工具都会自动把当时的数据复制为 <库名>.pre-restore-<时间戳>。
· 手动创建的还原点（⑥）以 <库名>.rollback-<时间戳> 保存，同样出现在列表中并标注"手动还原点"。
· 列表按时间倒序排列；同一次操作给主程序与 Optimized 包各留的备份会合并为一个时间点。

## 操作步骤
1. 点击「⑤ 恢复历史版本」，选择要恢复的时间点。
2. 确认对话框显示目标时间点；点击「是」。工具会先关闭应用、把当前数据另存一份备份，然后整库写回并逐文件复核。
3. 完成后启动应用确认。如仍不满意，可以再次打开「⑤」选择更早的时间点。

## 提示
· 恢复历史版本只修改应用本地数据，不会删除「文档\MSWB-存档」里的存档。
· 自动备份与还原点与实例数据同等大小；确认不再需要后，可在对应 LocalState 目录中手动删除旧的 .pre-restore-* / .rollback-* 目录释放空间。""",
        },
        "mark": {
            "title": "创建还原点",
            "body": r"""## 什么时候用
· 在进行不确定的操作（测试新版应用、手工改动、清理数据）之前，先留一个可回退的现场。
· 想给当前"正常运行"的数据状态做一个明确标记。

## 操作步骤
1. 建议先完全退出 Microsoft Whiteboard。
2. 点击「⑥ 创建还原点」。若应用正在运行，工具会提醒此时数据可能仍在写入、还原点可能不完整；建议先关闭应用再继续。
3. 完成后提示创建的库数量、文件数与时间。还原点保存在各包的 LocalState 目录，名称为 <库名>.rollback-<时间戳>。
4. 需要时进入「⑤ 恢复历史版本」，选择带"（手动还原点）"标记的那一项即可恢复。

## 提示
· 还原点只在本机，不会自动复制到「文档\MSWB-存档」；如需长期保留，请同时执行「① 保存存档」。
· 创建还原点不会修改当前数据。""",
        },
        "auto": {
            "title": "自动备份与存档保留",
            "body": r"""## 什么时候用
· 希望白板数据自动、定期留档，不必每次手动点「① 保存存档」。
· 存档目录里积累太多旧存档，想只保留最近若干份。

## 开启与设置
1. 在「概览」页点击「自动备份设置…」（也可在使用指引左侧选择本场景后点击底部按钮）。
2. 勾选「启用定时自动备份（Windows 计划任务）」。
3. 选择周期（按天、周或月）并填写执行时间（HH:MM，24 小时制）：
   · 按天：每 N 天，N 为 1–365（1 即每天），例如每 1 天 12:00；
   · 按周：每 N 周的星期几，N 为 1–52，例如每 1 周 周一 09:00；
   · 按月：每 N 个月的第几天，N 为 1–12，日期为 1–28（保证每月都有这一天），例如每 1 个月 1 日 12:00。
4. 设置「最多保留存档数」：默认 10；填 0 表示不限制。
5. 点击「保存并应用」。工具会注册名为 MSWB-ArchiveTool-AutoBackup 的 Windows 计划任务，状态显示"已注册"即生效。

## 执行与保留规则
· 到点后由 Windows 计划任务在后台调用本程序完成一次完整备份（内容与「① 保存存档」相同：整库 + 清单 + zip）。
· 即使本工具窗口没有打开，定时备份也会按时执行；后台运行时不会弹出任何界面。
· 保留规则对每次备份（手动与自动）都生效：备份成功后只保留最新的 N 份存档，更旧的存档目录与同名 zip 会一并删除。
· 刚创建的那一份永远不会被清理；设置为 0 时不删除任何存档。
· 自动备份仍保存在「文档\MSWB-存档」，与数据位于同一块磁盘；重要数据请另存一份到 U 盘或云盘。

## 注意
· 关闭「启用定时自动备份」并保存，会移除对应的计划任务，但不会删除已有存档。
· 手动「① 保存存档」同样受保留数量限制：若不想旧存档被清理，可把数量设为 0 或调大。
· 移动了程序所在文件夹后，请重新打开设置点一次「保存并应用」，让计划任务指向新路径。
· 也可用命令行完成同样的操作：py mswb.py autobackup（按设置备份一次并清理旧存档），或 py mswb.py backup --keep 5。""",
        },
        "pack": {
            "title": "导出迁移包（源设备）",
            "body": r"""## 什么时候用
· 准备把白板数据迁移到另一台电脑。
· 需要把一份存档带到没有网络的机器上。

## 操作步骤
· 快捷方式：在「概览」页点击「③ 导出迁移包」。工具取「文档\MSWB-存档」中最新的一份存档，打包为 桌面\白板存档-年月日-时分.mswbpack。
· 自选存档：在「高级 · 迁移包」页的「① 打包（源设备）」区域，选择任意存档目录或 zip（也可点击"使用上方所选备份"带入「高级 · 备份恢复」页中的路径），再点击「打包成 .mswbpack…」并选择保存位置。

## 说明
· .mswbpack 是 zip 格式的压缩包，内含存档的 index.json、manifest.json 与全部文件，逐文件保留 SHA-256。
· 打包前请确认数据是最新的：如果最近的修改还没有存档，请先「① 保存存档」再导出。
· 把 .mswbpack 通过 U 盘、移动硬盘或网络传到目标电脑，然后在目标电脑执行「④ 导入迁移包」。""",
        },
        "import": {
            "title": "导入迁移包（目标设备 / 换电脑）",
            "body": r"""## 适用场景
· 换了新电脑，想把旧电脑的白板数据搬过来。
· 重装系统或重装应用后恢复数据。

## 目标电脑准备
1. 安装与原电脑相同（或更新）版本的 Microsoft Whiteboard。
2. 启动一次应用，让它生成自己的本地数据目录，然后完全退出（任务栏托盘右键 → 退出，或在任务管理器确认没有 WhiteboardWRT.exe 进程）。

## 操作步骤
1. 在「概览」页点击「④ 导入迁移包」。
2. 在弹出的选择框中选择：
   · 是：选择一个迁移文件（.mswbpack 或 .zip）；
   · 否：选择一个已展开的存档目录（需包含 index.json）；
   · 取消：终止。
   也可以在「高级 · 迁移包」页「② 展开（目标设备）」区域先展开并校验，再在「高级 · 备份恢复」页对展开目录执行「恢复」。
3. 工具先校验迁移包（逐文件 SHA-256）；校验不通过会直接中止，不改动本机数据。
4. 确认后工具自动关闭应用、备份当前数据，再把存档写入本机并逐文件复核。
5. 启动 Microsoft Whiteboard 查看结果。

## 日志中正常会看到
· "应用当前使用 XXX（存档中为 YYY），按当前名称写入"：目标机库目录名与来源机不同，工具自动跟随目标机当前库名。
· "复核：N/N 个文件与存档逐字节一致"：写入完整。

## 注意
⚠ 目标电脑必须先安装应用并启动过一次，否则没有可供写入的数据目录。
· 迁移的只是本地缓存数据，不涉及云端内容；如果两份数据使用同一个微软账号，首次联网后应用可能与云端同步，请以应用内实际显示为准。
· 跨版本迁移已对 20.11214.5532.0 与 52.10201.5809.0 实测通过。""",
        },
        "merge": {
            "title": "融合两份存档",
            "body": r"""## 什么时候用
· 两台电脑各自用 Microsoft Whiteboard 记过白板，想把两边的白板放到同一台电脑上（不是整库替换）。
· 或者有一份旧存档，想把里面的白板并进当前的白板库，同时保留现有白板。

## 前提
· 两份存档须为同一代布局（当前 20.11214.x）。较早版本留下的旧布局存档（如 52.x 时代保存的）会提示中止：先用当前白板打开它、新建或编辑一块白板让应用自动升级，保存后再融合。
· 若两边都对同一块底板做过不同修改，以「存档 A（底库）」为准。

## 傻瓜式做法（推荐）
1. 在「概览」页点击「⑦ 融合两份存档」。
2. 按提示选择另一份存档：点「是」选压缩包（.zip / .mswbpack），点「否」选存档文件夹；工具会自动把当前本机白板数据当作底库。
3. 确认后等待融合完成；弹窗询问是否立即写入本机白板，点「是」即可：自动关闭白板 → 备份当前库 → 写入融合库。
4. 重新打开 Microsoft Whiteboard，图库即同时列出双方全部白板。

## 操作步骤（融合存档页签）
1. 打开「融合存档」页签。
2. 「存档 A（底库）」与「存档 B（并进来）」：各自可以是本工具做的备份存档文件夹 / zip、迁移包（.mswbpack），或 LocalState 下的 SURFACE-159.50 本地库目录，用「文件夹…」或「压缩包…」选择。
3. 「输出到」可留空（默认 文档\MSWB-存档\MSWB-Merged-<时间>），也可自选文件夹。
4. 点击「开始融合」并等待结束。日志会说明两份存档是同源（就地复活融合、不改号、拼桶链）还是不同源（改号隔离融合），并显示复活的骨架对象 / 改号对象数量、桶链拼接结果、融合后的图库行链、「引用计数校正」与回读复核结果。
5. 确认白板应用已退出后，点「写入本机白板…」并确认：工具会先把当前库另存为 .pre-restore-<时间戳>，再写入融合库。
6. 打开 Microsoft Whiteboard：图库同时列出双方的全部白板，逐张打开内容都在，逐张删除也不会闪退。

## 提示
· 融合只生成新库，不改两份输入。同源存档（同一台电脑 / 同一份底库）就地复活、不改号，所以「改号对象」为 0；异源存档（不同电脑 / 不同安装）才把同号不同值的对象搬到新号段，「改号对象」就是它们的数量。
· 融合后的库删除任意卡片都不会闪退，删到只剩最后一张再删、甚至删空也不闪退；删卡后的库重新打开、或再与另一份存档融合（被删的卡若另一份还有，会复活回来）也都正常；0 张卡的库重开时应用会自动新建一张空白白板。
· 命令行等价操作：py mswb.py merge A B -o 输出目录 [--apply --yes]。
· 结果不符预期：用「⑤ 恢复历史版本」回到写入前。""",
        },
        "reinstall": {
            "title": "重装、卸载、换机前后",
            "body": r"""## 卸载或重装 Microsoft Whiteboard 之前
1. 完全退出应用。
2. 在「概览」页执行「① 保存存档」，确认校验通过。
3. 建议再把存档目录（文档\MSWB-存档）或导出的 .mswbpack 复制到 U 盘 / 云盘。

## 卸载或重装之后
1. 启动一次应用，再完全退出，让它重新生成本地数据目录。
2. 想找回旧数据：点击「② 还原存档」选择刚才的存档，或点击「④ 导入迁移包」。
3. 启动应用确认内容。

## 换新电脑
1. 旧电脑：完全退出应用 →「① 保存存档」→「③ 导出迁移包」，把 .mswbpack 拷到新电脑。
2. 新电脑：安装并启动一次应用后退出 →「④ 导入迁移包」→ 启动应用确认。
3. 确认无误后，旧电脑上的存档建议保留一份，直到新电脑稳定使用一段时间。

## 系统盘重装 / 格式化
⚠ 存档默认保存在「文档\MSWB-存档」。如果系统盘会被格式化，请务必提前把存档复制到其他分区或外部存储。
· 还原点与自动备份位于应用数据目录（LocalState），重装系统时会一并丢失；长期保留请依赖「保存存档」。""",
        },
        "upgrade": {
            "title": "应用升级与降级",
            "body": r"""## 升级 Microsoft Whiteboard 之前
1. 退出应用，执行「① 保存存档」。
2. 如对当前状态很满意，可再点「⑥ 创建还原点」留一个本机回退点。

## 升级之后
1. 启动应用一次，让它按自己的流程迁移数据，然后退出。
2. 回到本工具执行「兼容性检查」（「概览」页按钮）：确认应用版本、库目录、键数量、比较器与日志状态正常。
3. 如升级后内容异常：执行「② 还原存档」选择升级前的存档。新版应用可能已经改动存储格式；若还原旧存档无效，请用「⑤ 恢复历史版本」回到升级后的状态，并向应用官方反馈。

## 降级到旧版本
⚠ 降级风险最高：新版写入的库可能不被旧版识别。
· 降级前务必执行「① 保存存档」；降级后如需回退数据，使用存档 +「② 还原存档」，不要依赖旧版本自动兼容新库。

## 兼容性
· 已验证版本：20.11214.5532.0、52.10201.5809.0。
· 只要存储结构未变（LocalState 下 SURFACE-*.50 仍是 LevelDB 库），备份、还原、迁移都可继续使用。
· 「兼容性检查」如果报告读取失败或比较器未知，备份与整库还原通常仍然可用；键值解析类高级功能可能受影响。""",
        },
        "states": {
            "title": "状态与结果判读（排错）",
            "body": r"""## 一、状态区怎么看
· 本机数据：找到的本地库数量与总大小。显示"未检测到本机白板数据"时，请先启动一次应用再点刷新。
· 最近存档 / 共 N 份：最近一次成功创建的存档及其时间、文件数、大小。
· 可恢复的历史版本：可用于「⑤ 恢复历史版本」的时间点数量。
· 应用状态：Microsoft Whiteboard 是否正在运行；写入前工具会要求关闭。

## 二、校验结果
· 完好 N，不符 0，缺失 0：存档完整，可以放心还原。
· 不符 X：文件内容与清单中的 SHA-256 不一致，存档已损坏或被修改。请勿使用，重新保存存档。
· 缺失 X：存档目录里缺少清单中记录的文件，通常是复制不完整。请重新保存或重新导出。

## 三、常见提示与处理
· "Microsoft Whiteboard 正在运行"：写入类操作需要先退出应用。按提示选择"是"由工具关闭，或手动退出后重试；未保存的内容会丢失。
· "存档校验未通过……已中止"：本次还原 / 导入没有改动本机数据。请换一份完好的存档，或重新「① 保存存档」。
· "复核 X 一致 / Y 不符"：写入后磁盘文件与存档不一致，多为杀毒软件或同步盘在写入后修改了文件。可重试，或用「⑤ 恢复历史版本」退回。
· 还原成功但应用仍显示旧内容：完全退出应用（托盘右键退出）再重新启动；仍无效时，确认没有同时运行其他版本的白板。
· 应用显示空白或内容缺失：应用没有采用写入的缓存（版本差异或云端覆盖）。可用「⑤ 恢复历史版本」退回操作前状态。
· "未检测到本机白板数据"：应用尚未启动过、已卸载，或数据目录被清理。启动一次应用后再刷新。
· "无法关闭应用"：请手动在任务管理器结束 WhiteboardWRT.exe 后重试。
· 「④ 导入迁移包」提示迁移包不完整：迁移包在传输中损坏。请重新从源设备导出并传输，不要使用展开失败的内容。
· 还原点 / 自动备份占用空间较大：在 %LOCALAPPDATA%\Packages\Microsoft.Whiteboard*\LocalState 下可看到 <库名>.pre-restore-* 与 <库名>.rollback-* 目录；确认不需要后手动删除旧目录即可。""",
        },
        "faq": {
            "title": "常见问题",
            "body": r"""## 为什么不能只导出其中一块白板？
Microsoft Whiteboard 的本地数据是一个整体 LevelDB 对象库：每块白板的对象都与库级结构、索引相互引用，应用也没有提供单块白板的导出/导入接口。因此本工具以整库为单位备份、迁移；想把两份存档里的白板合到一起，请用「融合存档」（2.6.0 起）。详见「关于本工具」。

## 能把两份存档合并成更多白板吗？
能（v2.6.0 起）。在「融合存档」页选择两份存档（文件夹、zip、迁移包或本地库目录均可），点「开始融合」即可：融合后的图库同时列出双方的全部白板，逐张打开后各自的内容都在。两份存档须来自同一白板版本（20.11214.x）；若两边对同一块底板都做过不同修改，以存档 A（底库）为准。融合只生成新库，不改动两份输入。

## 还原会覆盖掉我现在的数据吗？
会整库替换，但替换前会自动把当前数据备份为 <库名>.pre-restore-<时间戳>，可在「⑤ 恢复历史版本」中找回。

## 存档可以跨电脑使用吗？库目录名不一样怎么办？
可以。还原 / 导入时工具会跟随目标电脑当前使用的库目录名写入，不需要手动改名。

## .whiteboard 文件能导入应用吗？
不能。桌面版应用不读取 .whiteboard 文件，它属于网页版格式。「高级 · 白板文件」页只提供结构分析、甄别和导出，不写入应用。

## SVG 能变成可编辑墨迹吗？
不能。可以在「高级 · 白板文件」页把含几何信息的 SVG 渲染为高分辨率 PNG，再在应用内以图片插入。

## 自动备份和还原点存在哪里？占多少空间？
存在应用数据目录 LocalState 下、与当前库同级，名称带 .pre-restore- 或 .rollback- 后缀，大小与当前数据相当（约几十 MB 到上百 MB）。确认不需要后可手动删除。

## 工具会联网或上传我的数据吗？
不会。工具不联网，不包含遥测，数据只在本机读写。

## .zclboard 是什么？为什么没有备份？
它是另一款白板应用的存档格式，与本工具处理的 Microsoft Whiteboard 无关；扫描时只统计跳过数量。

## 怎么用命令行操作？
图形界面的功能也都可以通过命令行完成，适合批量或定时使用，例如：
$ py mswb.py backup
$ py mswb.py verify "D:\存档目录"
$ py mswb.py pack "D:\存档目录" -o D:\wb.mswbpack
完整命令列表见 README 的「命令行参考」一节，或运行 py mswb.py --help。""",
        },
        "limits": {
            "title": "功能边界与安全说明",
            "body": r"""## 工具做什么
· 整库备份（①）、整库还原（②）、迁移包导出 / 导入（③④）、写入前自动备份与历史版本恢复（⑤）、手动还原点（⑥）。
· 融合两份存档（「融合存档」页 / 命令行 merge）：图库同时列出双方全部白板，各自内容逐张可打开。
· 写入前自动备份并核对文件数；还原前按清单逐文件校验；写入后逐文件复核。
· 所有操作只针对本机 Microsoft Whiteboard 的本地数据目录，不修改云端内容。

## 工具不做什么
· 不导出 / 导入单块白板（应用没有该接口）。
· 不逐对象合并同一块底板在两份存档里的不同修改（以底库 A 为准）。
· 不把 .whiteboard 文件写入应用；不把 SVG 转成可编辑墨迹。
· 不读取、不备份、不转换 .zclboard 文件。
· 不联网、不上传、不收集数据。

## 安全建议
· 重要操作前先执行「① 保存存档」，并把存档复制到另一块磁盘或云盘。
· 写入类操作前完全退出 Microsoft Whiteboard。
· 首次使用请阅读免责声明与「关于本工具」。
· 定期运行「兼容性检查」，尤其是在应用升级后。
⚠ 自动备份与还原点与原始数据在同一块磁盘，不能替代异地或离线存档。

## 免责声明（摘要）
· 本工具为第三方开源软件，与 Microsoft Corporation 无关联，未获其授权或认可；Microsoft Whiteboard 为其商标。
· 工具直接读写应用本地数据库，存在固有风险；作者不对数据丢失或损坏承担责任。
· 本软件按"原样"提供，不附带任何明示或暗示的担保。完整内容见首次启动的免责声明与 README。""",
        },
    },

    "en": {
        "start": {
            "title": "Quick Start",
            "body": r"""## In one minute
· The tool does five things: save an archive (backup), restore an archive, merge two archives, export/import a migration pack, and restore a previous version.
· Every write operation first backs up the current data automatically and verifies each file with SHA-256.
· It only works on Microsoft Whiteboard's local data on this PC. Cloud content is never touched and the tool never goes online.

## Recommended flow
1. Start Microsoft Whiteboard once so it creates or opens its data, then exit it completely (right-click the tray icon → Exit).
2. Open the Overview tab of this tool and confirm the status shows "Local data: N store(s)".
3. Click "① Save Archive" and wait for "Archive verification passed". Keep this archive as your safety net.
4. Moving to a new PC: "③ Export Migration Pack" on the source PC → "④ Import Migration Pack" on the target PC.
5. If a result is not what you expected: click "⑤ Restore History" and pick a point in time from before the operation.

## Before writing
⚠ Before restore, import and history restore, the tool asks you to close Microsoft Whiteboard. Unsaved whiteboard content will be lost.
· Archives are stored in "Documents\MSWB-存档" by default. Copy them to another drive or cloud storage regularly.
· Each automatic pre-write backup uses disk space comparable to your data. Delete old backups yourself once you have confirmed the result.

## Every scenario
Pick one in "Scenario Guides" on the left: routine backup, restore, restore history, create restore point, export migration pack, import migration pack (new PC), merge two archives, reinstall/new PC, upgrade/downgrade, troubleshooting, FAQ, scope and limits.""",
        },
        "backup": {
            "title": "Save Archive (Routine Backup)",
            "body": r"""## When to use
· On first use, or when you have not backed up for a long time.
· Before installing, uninstalling or reinstalling Microsoft Whiteboard.
· Before upgrading or downgrading the app.
· Before upgrading Windows, replacing a drive or reinstalling the system.
· Before moving data to another PC.

## Steps
1. On the Overview tab, click "① Save Archive".
2. Wait for it to finish. The tool copies every Whiteboard local store (main and Optimized packages) and any .whiteboard files found on disk into the archive folder, and writes manifests (manifest.json, index.json) plus a zip copy.
3. When "Archive Created" appears, confirm the verification shows "OK N, mismatch 0, missing 0" and choose whether to open the archive folder.
4. Optional: copy the archive folder or zip to a USB drive, external disk or cloud storage as an independent copy.

## Reading the result
· Archive location: Documents\MSWB-存档\MSWB-Backup-YYYYMMDD-HHMMSS\ (the same-named .zip is the compressed copy).
· The archive records size, modified time and SHA-256 for every file. Verify it later on the Advanced · Backup & Restore tab, or with the CLI: mswb.py verify.
· Mismatch or missing files mean the archive was not written completely (disk full, security software blocking, or an unreadable source file). Do not use that archive: free some disk space, run "Save Archive" again; if it still fails, report the message on the project's Issues page.

## Notes
· Saving only reads data and never modifies anything, so it also works while the app is running; for a consistent snapshot, exiting the app first is still recommended.
· By default archives live in "Documents\MSWB-存档", on the same drive as the Whiteboard data. If that drive fails, both are lost — keep a copy elsewhere.""",
        },
        "restore": {
            "title": "Restore an Archive",
            "body": r"""## When to use
· You deleted or changed whiteboard content by mistake and need an earlier state.
· After a reinstall, a failed upgrade or data corruption, when a known-good archive exists.
· You received an archive created by this tool and want to write it back to this PC.

## Before you start
· The archive must be complete: on the Advanced · Backup & Restore tab, select it and click "Verify" — the result should be "mismatch 0, missing 0". Restore also verifies automatically and refuses damaged archives.
⚠ Exit Microsoft Whiteboard completely (tray icon → Exit). If the app is running, the tool asks whether to close it now; unsaved content will be lost.

## Steps
1. On the Overview tab, click "② Restore Archive" and pick an archive from the list (newest first, latest selected by default). With only one archive it goes straight to confirmation.
   Alternatively, enter or browse an archive folder / zip in the "Restore / Verify" area of the Advanced · Backup & Restore tab, then click "Restore".
2. The confirmation dialog shows the archive path; click Yes to continue.
3. Wait for completion. The tool will:
   · save the current local data as <store>.pre-restore-<timestamp> (automatic backup);
   · replace the local stores with the archive (the store folder name follows the one the app currently uses on this PC);
   · verify every file against the manifest by SHA-256.
4. Click OK, then start Microsoft Whiteboard to check the result.

## Reading the result
· "verified N match / 0 mismatch": the write succeeded. If the app still shows old content, exit it completely and start it again.
· Any "mismatch": disk files were changed by another program (often antivirus or sync software). The archive itself is fine — retry with sync/protection paused, or roll back with "⑤ Restore History".
· The app is empty or misses content after restore: the app did not adopt the written cache (usually a version difference or cloud overwrite). The data was written; roll back anytime with "⑤ Restore History".""",
        },
        "rollback": {
            "title": "Restore History (Roll Back)",
            "body": r"""## When to use
· You just restored or imported, but the result is not what you expected.
· You want to return to the state before a write operation.

## Where previous versions come from
· Before every write (② Restore, ④ Import, and ⑤ Restore History itself), the tool copies the current data to <store>.pre-restore-<timestamp>.
· Manual restore points (⑥) are saved as <store>.rollback-<timestamp>; they also appear in the list, marked "manual restore point".
· The list is sorted newest first. Backups made for the main and Optimized packages in one operation are merged into one entry.

## Steps
1. Click "⑤ Restore History" and choose a point in time.
2. The confirmation shows the target time; click Yes. The tool closes the app, saves the current data as another backup, then writes the archive back and verifies every file.
3. Start the app to confirm. If still not satisfied, open "⑤" again and pick an earlier time.

## Notes
· Restore History only changes the app's local data; archives in "Documents\MSWB-存档" are never deleted.
· Automatic backups and restore points take as much disk space as your data. When no longer needed, delete old .pre-restore-* / .rollback-* folders in the corresponding LocalState folder to free space.""",
        },
        "mark": {
            "title": "Create a Restore Point",
            "body": r"""## When to use
· Before an uncertain operation (trying a new app version, manual edits, cleaning data), keep a known state to return to.
· To mark the current "working" state explicitly.

## Steps
1. Exit Microsoft Whiteboard first (recommended).
2. Click "⑥ Create Restore Point". If the app is running, the tool warns that data may still be written and the restore point could be incomplete; close the app first if possible.
3. When done, it reports the number of stores, files and the time. Restore points live in each package's LocalState folder as <store>.rollback-<timestamp>.
4. To restore, open "⑤ Restore History" and pick the entry marked "(manual restore point)".

## Notes
· Restore points stay on this PC and are not copied into "Documents\MSWB-存档" automatically. For long-term retention, also run "① Save Archive".
· Creating a restore point never modifies current data.""",
        },
        "auto": {
            "title": "Auto Backup & Retention",
            "body": r"""## When to use
· You want Whiteboard data archived automatically on a schedule without clicking "① Save Archive" each time.
· The archive folder has accumulated too many old archives and you only want to keep the latest few.

## Enable and configure
1. On the Overview tab click "Auto Backup Settings…" (or pick this scenario in the Guide tab and click the button at the bottom).
2. Tick "Enable scheduled auto backup (Windows Task Scheduler)".
3. Choose the interval (days, weeks or months) and the run time (HH:MM, 24-hour clock):
   · Daily: every N days, N from 1 to 365 (1 = every day), e.g. every 1 day at 12:00;
   · Weekly: every N weeks on a weekday, N from 1 to 52, e.g. every 1 week on Monday at 09:00;
   · Monthly: every N months on a day of month, N from 1 to 12 and day 1–28 (so it exists in every month), e.g. every 1 month on day 1 at 12:00.
4. Set "Max archives to keep": default 10; 0 means unlimited.
5. Click "Save & Apply". The tool registers a Windows scheduled task named MSWB-ArchiveTool-AutoBackup; the status shows "Registered" once active.

## How it runs and what is kept
· On schedule, Windows Task Scheduler invokes this program in the background to run a full backup (same content as "① Save Archive": complete stores + manifest + zip).
· Scheduled backups run even when this window is closed; nothing is shown on screen when running in the background.
· Retention applies to every backup (manual and scheduled): after a successful backup only the latest N archives are kept; older archive folders and matching zips are deleted together.
· The archive just created is never removed; setting 0 deletes nothing.
· Auto backups still live in "Documents\MSWB-存档", on the same drive as your data — copy important archives to a USB drive or cloud storage as well.

## Notes
· Turning off "Enable scheduled auto backup" and saving removes the scheduled task but keeps existing archives.
· Manual "① Save Archive" is also subject to the retention limit; set it to 0 or a larger number if you want to keep older archives.
· If you move the program folder, open the settings and click "Save & Apply" again so the scheduled task points to the new path.
· The same can be done from the command line: py mswb.py autobackup (uses the settings to back up once and prune), or py mswb.py backup --keep 5.""",
        },
        "pack": {
            "title": "Export Migration Pack (Source PC)",
            "body": r"""## When to use
· You are about to move Whiteboard data to another PC.
· You need to carry an archive to a machine without network access.

## Steps
· Shortcut: on the Overview tab click "③ Export Migration Pack". The tool takes the latest archive in "Documents\MSWB-存档" and packs it to Desktop\白板存档-YYYYMMDD-HHMM.mswbpack.
· Choose an archive yourself: on the Advanced · Migration Pack tab, section "① Pack (source device)", select any archive folder or zip (or click "Use backup selected above" to bring in the path from Advanced · Backup & Restore), then click "Pack as .mswbpack…" and choose where to save.

## Notes
· A .mswbpack is a zip file containing the archive's index.json, manifest.json and all files, with SHA-256 kept per file.
· Make sure the data is current: if recent edits have not been archived yet, run "① Save Archive" before exporting.
· Copy the .mswbpack to the target PC via USB drive, external disk or network, then run "④ Import Migration Pack" there.""",
        },
        "import": {
            "title": "Import Migration Pack (Target PC)",
            "body": r"""## When to use
· You bought a new PC and want to bring the old whiteboard data over.
· You reinstalled Windows or the app and need to recover the data.

## Prepare the target PC
1. Install the same (or a newer) version of Microsoft Whiteboard as on the source PC.
2. Start the app once so it creates its local data folder, then exit completely (tray icon → Exit, or confirm in Task Manager that no WhiteboardWRT.exe process remains).

## Steps
1. On the Overview tab, click "④ Import Migration Pack".
2. In the prompt choose:
   · Yes: pick a migration file (.mswbpack or .zip);
   · No: pick an unpacked archive folder (must contain index.json);
   · Cancel: stop.
   Alternatively, unpack and verify first in section "② Unpack (target device)" of the Advanced · Migration Pack tab, then click "Restore" on that folder in Advanced · Backup & Restore.
3. The tool verifies the pack (SHA-256 per file). If verification fails it stops without touching local data.
4. After confirmation it closes the app, backs up current data, writes the archive and verifies every file.
5. Start Microsoft Whiteboard to check the result.

## Normal log lines
· "App currently uses XXX (archive has YYY), writing with the current name": the target's store folder name differs from the source; the tool follows the target's current name automatically.
· "Verified: N/N files identical to the archive": the write is complete.

## Notes
⚠ The target PC must have the app installed and started once; otherwise there is no data folder to write into.
· Only local cache data is migrated; cloud content is not involved. If both installs use the same Microsoft account, the app may sync with the cloud after going online — trust what the app actually shows.
· Cross-version migration has been tested with 20.11214.5532.0 and 52.10201.5809.0.""",
        },
        "merge": {
            "title": "Merge Two Archives",
            "body": r"""## When to use
· You used Microsoft Whiteboard on two PCs and want the whiteboards of both on one PC (not a whole-store replace).
· Or you have an older archive whose whiteboards you want to add to the current library while keeping the whiteboards already there.

## Requirements
· Both archives must use the same layout generation (current 20.11214.x). An archive in the older layout (saved under 52.x) is rejected with a message: open it once in the installed Whiteboard, create or edit a whiteboard so the app upgrades it, save it, then merge.
· If both sides edited the same base whiteboard differently, Archive A (base) wins.

## The easy way (recommended)
1. On the Overview tab click "⑦ Merge Two Archives".
2. When asked, pick the other archive: Yes = an archive zip (.zip / .mswbpack), No = an archive folder; your current Whiteboard data is used as the base automatically.
3. Confirm and wait. When asked whether to write to Whiteboard now, click Yes: Whiteboard closes → current library is backed up → merged library is written.
4. Reopen Microsoft Whiteboard; the gallery lists all whiteboards from both sides.

## Steps (Merge Archives tab)
1. Open the "Merge Archives" tab.
2. "Archive A (base)" and "Archive B (to merge in)": each can be a backup archive folder / zip created by this tool, a migration pack (.mswbpack), or a SURFACE-159.50 store folder under LocalState — pick with "Folder…" or "Zip/Pack…".
3. "Output to" can stay empty (default Documents\MSWB-存档\MSWB-Merged-<time>) or point to a folder you choose.
4. Click "Start Merge" and wait. The log states whether the archives are same-origin (in-place revival, no remapping, bucket chains spliced) or different-origin (remap-and-isolate), then shows the revived skeleton / remapped objects, the bucket-chain splice result, the merged gallery row chain, the reference-count recalibration and the read-back verification.
5. Once Whiteboard is closed, click "Write to Whiteboard…" and confirm: the current library is first saved as .pre-restore-<timestamp>, then the merged library is written.
6. Open Microsoft Whiteboard: the gallery lists all whiteboards from both sides, each opens with its own content, and every card deletes cleanly without crashing.

## Notes
· Merging only creates a new library and never modifies the two inputs. Same-origin archives (same PC / same base library) are revived in place without remapping, so "remapped objects" is 0; only different-origin archives (different PCs / installations) move same-ID/different-content objects to a fresh ID range, and that count is "remapped objects".
· After merging, deleting any card never crashes — not even the last remaining card, or deleting to zero; the post-deletion library reopens normally and merges again with another archive (a deleted card still present in the other archive comes back). Reopening a 0-card library makes the app create a blank whiteboard automatically.
· Command-line equivalent: py mswb.py merge A B -o OUTDIR [--apply --yes].
· Not what you expected? Use "⑤ Restore History" to go back to before the write.""",
        },
        "reinstall": {
            "title": "Reinstall / Uninstall / New PC",
            "body": r"""## Before uninstalling or reinstalling Microsoft Whiteboard
1. Exit the app completely.
2. On the Overview tab run "① Save Archive" and confirm verification passes.
3. Also copy the archive folder (Documents\MSWB-存档) or the exported .mswbpack to a USB drive / cloud storage.

## After uninstalling or reinstalling
1. Start the app once, then exit it completely so it creates its local data folder again.
2. To bring old data back: click "② Restore Archive" and pick the archive, or click "④ Import Migration Pack".
3. Start the app to confirm.

## New PC
1. Old PC: exit the app → "① Save Archive" → "③ Export Migration Pack"; copy the .mswbpack to the new PC.
2. New PC: install the app, start it once and exit → "④ Import Migration Pack" → start the app to confirm.
3. Once confirmed, keep the archive on the old PC for a while until the new PC has been stable.

## System reinstall / drive format
⚠ Archives are stored in "Documents\MSWB-存档" by default. If the system drive will be formatted, copy the archive to another partition or external storage first.
· Restore points and automatic backups live in the app data folder (LocalState) and are lost with a system reinstall. For long-term retention, rely on "Save Archive".""",
        },
        "upgrade": {
            "title": "App Upgrade & Downgrade",
            "body": r"""## Before upgrading Microsoft Whiteboard
1. Exit the app and run "① Save Archive".
2. If you are happy with the current state, also click "⑥ Create Restore Point" for a local fallback.

## After upgrading
1. Start the app once so it migrates data in its own way, then exit.
2. Back in this tool, run "Compatibility Check" (button on the Overview tab): make sure app version, store folders, key count, comparator and log status look normal.
3. If content looks wrong after the upgrade: run "② Restore Archive" and pick the pre-upgrade archive. The new app may already have changed the storage format; if restoring the old archive does not help, use "⑤ Restore History" to return to the post-upgrade state and report to Microsoft.

## Downgrading to an older version
⚠ Downgrading is the riskiest case: stores written by the new version may not be recognized by the old one.
· Always run "① Save Archive" before downgrading. To get data back afterwards, use the archive with "② Restore Archive"; do not rely on the old version reading the new store on its own.

## Compatibility
· Verified versions: 20.11214.5532.0 and 52.10201.5809.0.
· As long as the storage layout is unchanged (SURFACE-*.50 under LocalState is still a LevelDB store), backup, restore and migration keep working.
· If "Compatibility Check" reports a read failure or an unknown comparator, backup and full-store restore usually still work; key-value analysis features may be affected.""",
        },
        "states": {
            "title": "Status & Troubleshooting",
            "body": r"""## 1. Reading the status area
· Local data: number and total size of local stores found. If it says "No local Whiteboard data found", start the app once and click Refresh.
· Latest archive / N total: the most recent successful archive with time, file count and size.
· Restorable versions: how many points in time are available for "⑤ Restore History".
· App status: whether Microsoft Whiteboard is running; write operations require it to be closed.

## 2. Verification results
· OK N, mismatch 0, missing 0: the archive is complete and safe to restore.
· Mismatch X: file content differs from the SHA-256 in the manifest — the archive is damaged or modified. Do not use it; save a new archive.
· Missing X: files listed in the manifest are absent from the archive folder, usually an incomplete copy. Save or export again.

## 3. Common messages and what to do
· "Microsoft Whiteboard is running": exit the app before write operations. Choose Yes in the prompt to let the tool close it, or exit manually and retry; unsaved content will be lost.
· "Archive verification failed … Aborted": restore/import did not change local data. Use another intact archive, or run "① Save Archive" again.
· "verified X match / Y mismatch": disk files differ from the archive after writing — often antivirus or sync software modified them. Retry, or roll back with "⑤ Restore History".
· Restore succeeded but the app still shows old content: exit the app completely (tray icon → Exit) and start it again; also make sure no other Whiteboard version is running.
· The app is blank or misses content: the app did not adopt the written cache (version difference or cloud overwrite). Roll back with "⑤ Restore History".
· "No local Whiteboard data found": the app has never started, was uninstalled, or its data folder was cleaned. Start it once and refresh.
· "Cannot close the app": end WhiteboardWRT.exe in Task Manager and retry.
· "④ Import Migration Pack" says the pack is incomplete: it was damaged in transit. Export and transfer again; do not use the failed unpacked content.
· Restore points / auto backups take noticeable space: look under %LOCALAPPDATA%\Packages\Microsoft.Whiteboard*\LocalState for <store>.pre-restore-* and <store>.rollback-* folders; delete old ones manually once you are sure you do not need them.""",
        },
        "faq": {
            "title": "FAQ",
            "body": r"""## Why can't I export just one whiteboard?
Microsoft Whiteboard keeps everything in one LevelDB store: each whiteboard's objects cross-reference library-level structures and indices, and the app offers no single-whiteboard export/import. This tool therefore backs up and migrates complete stores. To combine the whiteboards of two archives into one, use "Merge Archives" (since v2.6.0). See "About".

## Can two archives be merged into more whiteboards?
Yes (since v2.6.0). Open the "Merge Archives" tab, pick the two archives (folder, zip, migration pack or store folder) and click "Start Merge": the merged gallery lists all whiteboards from both sides, and each opens with its own content. Both archives must come from the same Whiteboard version (20.11214.x); if both sides edited the same base whiteboard differently, Archive A (base) wins. Merging only creates a new library; both inputs stay untouched.

## Will restoring overwrite my current data?
It replaces the whole store, but first saves the current data as <store>.pre-restore-<timestamp>, which you can recover in "⑤ Restore History".

## Can archives be used on another PC? The store folder name is different.
Yes. Restore/import follows the store folder name the target PC currently uses; no manual renaming is needed.

## Can .whiteboard files be imported into the app?
No. The desktop app does not read .whiteboard files; that format belongs to the web version. "Advanced · Whiteboard Files" only analyzes, identifies and exports them; nothing is written to the app.

## Can SVG become editable ink?
No. On the Advanced · Whiteboard Files tab, an SVG with geometry can be rendered to a high-resolution PNG, then inserted in the app as a picture.

## Where are auto backups and restore points stored? How much space do they use?
In the app data folder LocalState, next to the current store, with a .pre-restore- or .rollback- suffix. Their size is comparable to your data (tens to a few hundred MB). Delete old ones manually when no longer needed.

## Does the tool go online or upload my data?
No. It never connects to the network, has no telemetry, and only reads/writes local files.

## What is .zclboard? Why isn't it backed up?
It belongs to a different whiteboard app and is unrelated to Microsoft Whiteboard. Scanning only counts how many files were skipped.

## How do I use the command line?
Every GUI feature is also available from the command line, which is handy for batch or scheduled use, for example:
$ py mswb.py backup
$ py mswb.py verify "D:\archive-folder"
$ py mswb.py pack "D:\archive-folder" -o D:\wb.mswbpack
See the "Command-line reference" in the README, or run py mswb.py --help.""",
        },
        "limits": {
            "title": "Scope, Limits & Safety",
            "body": r"""## What the tool does
· Full-store backup (①), full-store restore (②), migration pack export/import (③④), automatic pre-write backups with history restore (⑤), manual restore points (⑥).
· Merge two archives ("Merge Archives" tab / CLI merge): the gallery lists every whiteboard from both sides, each opening with its own content.
· Backs up automatically before every write and checks file counts; verifies every file against the manifest before restoring; verifies every file again after writing.
· Works only on Microsoft Whiteboard's local data folders on this PC; cloud content is never modified.

## What the tool does not do
· Export/import a single whiteboard (the app has no such interface).
· Merge per-object edits made to the same base whiteboard in both archives (Archive A wins).
· Write .whiteboard files into the app, or turn SVG into editable ink.
· Read, back up or convert .zclboard files.
· Go online, upload or collect data.

## Safety advice
· Before important operations, run "① Save Archive" and copy the archive to another drive or cloud storage.
· Exit Microsoft Whiteboard completely before write operations.
· Read the disclaimer and "About" on first use.
· Run "Compatibility Check" regularly, especially after app upgrades.
⚠ Automatic backups and restore points live on the same drive as the original data; they cannot replace off-site or offline archives.

## Disclaimer (summary)
· Third-party open-source software, not affiliated with, authorized by or endorsed by Microsoft Corporation; Microsoft Whiteboard is its trademark.
· The tool reads and writes the app's local database directly, which carries inherent risk; the author accepts no liability for data loss or corruption.
· Provided "AS IS", without warranty of any kind. See the first-run disclaimer and the README for the full text.""",
        },
    },
}


def guide_topics(lang=None):
    """返回当前语言（或指定语言）的场景指引列表。"""
    code = valid_lang(lang) or LANG
    table = GUIDE.get(code) or GUIDE[DEFAULT_LANG]
    acts = dict(GUIDE_ORDER)
    out = []
    for tid, _ in GUIDE_ORDER:
        item = table.get(tid) or GUIDE[DEFAULT_LANG].get(tid) or {}
        out.append({"id": tid, "title": item.get("title", tid),
                    "body": item.get("body", ""), "action": acts.get(tid)})
    return out
