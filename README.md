# MSWB 存档工具 · Microsoft Whiteboard 本地库备份 / 迁移 / 融合

一个**独立的小工具**，用来给微软官方白板（Microsoft Whiteboard，UWP 版）的本地数据做存档、换机迁移，以及把两份存档合成一份。

> 不是微软官方产品，与 Microsoft 无任何关联。它直接读写白板的本地数据目录，**请先存档再动手**。

![界面](docs/screenshot.png)

## 为什么需要它

官方白板**没有**任何文件式的“导出 / 导入”按钮：

- `AppxManifest.xml` 里没有 `.whiteboard` 文件关联，主程序 `WhiteboardWRT.dll`（138 MB）里也搜不到 `.whiteboard` 的读写路径；
- 白板数据只存在于两处：应用本地库（`%LOCALAPPDATA%\Packages\Microsoft.Whiteboard_*\LocalState\<库名>`，LevelDB 键值库 + 图片资产）和云端。

所以“导出白板再导回去”在现实里只有一个可靠形态：**把本地库整份快照下来，需要时整库写回**。这个工具就是把这件事做成双击可用的程度。

## 下载

到 [Releases](../../releases) 下载 `MSWB-archive-tool-v2.0.0.exe`，双击即可，**不需要装 Python**。

- 单文件约 11 MB，Windows 10/11 x64。
- 没有数字签名，SmartScreen 可能提示“未知发布者”：点“更多信息 → 仍要运行”。
- 也可以直接用源码跑：`py mswb_gui.py`（需要 Python 3.9+，只用标准库）。

## 五个按钮

| 按钮 | 什么时候点 | 它会做什么 |
|---|---|---|
| **① 保存存档** | 卸载、重装、换机、升级前 | 把本机白板数据整份存到 `文档\MSWB-存档\<时间>`，存完自动校验并给结论 |
| **② 还原存档** | 数据被弄乱 / 重装之后 | 校验存档 → 自动退出白板 → 先把现有数据另存 → 整库写回 |
| **③ 拷到别的电脑** | 准备换机器 | 把最近那份存档打成单个 `.mswbpack` 放到桌面 |
| **④ 从别的电脑导入** | 在新机器上 | 解开 → 逐文件校验 → 退出白板 → 放回本机（可选择“融合”保留新机原有白板） |
| **⑤ 合并两份存档** | 两台机器各有一批板子 | 生成一份新存档（**原来两份不动**），逐对象核对，可立即放回本机 |

底部还有 **版本兼容性自检**：告诉你装的白板是哪个版本、库在哪、多少对象、LevelDB 比较器、journal 状态、能不能融合。

## 它靠什么工作

- **读**：自己实现的只读 LevelDB 解析器（SSTable block / snappy / journal 重放），不依赖任何第三方库。
- **写**：不重写 SST、不改 MANIFEST，只往库的 `*.log`（journal）末尾**追加合法的写记录**，序号从当前最大值 +1 开始；单条超过 32 KB 按 LevelDB 规范切成 FIRST/MIDDLE/LAST 片段，CRC32C 逐条计算。应用下次打开时按正常恢复流程合并进去。
- **校验**：存档里 `manifest.json` 记录每个文件的 SHA-256，还原/融合后逐文件复核，并在日志里打印“复核 N/N 一致”。

**实测数据**（真实数据，非模拟）：

| 场景 | 结果 |
|---|---|
| 备份 + 校验 | 119 文件 / 79.7 MB，完好 119、不符 0、缺失 0 |
| 迁移包往返 | 79.7 MB → 23.7 MB，展开后 119/0/0 |
| 恢复 = 整库替换 | 目标库 110 文件 / 80 ldb，0 个旧文件残留 |
| 融合（149,596 + 727,232 对象） | 并入 590,153，得到 739,749 对象；存档侧 727,232 个全部到位 |
| 融合存档还原到空库 | 读回 739,749 键，journal 扫描 3,967 条记录、收尾干净 |

## 诚实边界

- **不做“假装成功”**：不能做的直接说不能，不生成打不开的文件糊弄人。
- 融合只保证**对象并集完整**；“应用如何把对象组织成白板列表”没有公开 schema，所以**两边板子是否都出现在列表里，必须在目标机上打开应用亲眼确认**。不成用 `.pre-restore-*` 留底回退。
- `LocalState` 根目录那两个 `.storage`（登录会话状态）**不备份、不迁移**——换机后带着旧会话容易出现“应用以为自己已登录”的怪状态。
- `.whiteboard` 文件属于另一代产品（Fluid 容器），本机 UWP 应用读不了；工具能无损解析其容器/树并重建，也能甄别“真·原生对象”与“自己合成的样本”，但**不会假装能把任意 `.whiteboard` 渲成图**（画布对象几何在内核字段里，无公开 schema）。
- 不处理 `.zclboard`（那是另一款白板的自有存档）。
- 跨版本：备份/还原几乎不受版本影响；融合额外依赖 LevelDB journal 和字节序比较器，自检会逐项确认。**降级风险最大**（旧版可能不认新版库），降级前务必存档。

## 命令行

```
mswb scan                                    # 扫描本机数据源
mswb backup [-o DIR]                         # 全量备份
mswb verify ARCHIVE                          # 校验（目录 / zip / .mswbpack）
mswb list ARCHIVE                            # 列出内容
mswb restore ARCHIVE --yes [--keep-existing] # 整库替换 / 融合保留现有
mswb merge A B [-o DIR]                      # 两份存档合成一份
mswb pack ARCHIVE -o X.mswbpack              # 打迁移包
mswb unpack X.mswbpack                       # 展开并校验
mswb dump [--store DIR]                      # 本地库 → kv.jsonl.gz / texts.txt / assets/
mswb doctor                                  # 版本兼容性自检
mswb selftest                                # 自检
mswb check FILE.whiteboard                   # 甄别真伪
mswb info FILE.whiteboard                    # 结构明细
mswb export FILE.whiteboard                  # 导出 JSON / SVG / 字符串 / 内嵌图片
mswb build IR.json -o OUT.whiteboard         # 由 JSON 重建（往返一致）
mswb svg IN.svg -o OUT.png                   # SVG 渲成高分辨率 PNG
```

## 免责声明

- 非官方工具，按“现状”提供，不提供任何担保；使用风险自负。
- 它会**写**你的白板本地库。每次写入前都会自动留 `.pre-restore-<时间戳>`，但仍**强烈建议先点 ① 保存存档**。
- 不联网、不上传任何数据，所有处理都在本机完成。

## License

MIT，见 [LICENSE](LICENSE)。
