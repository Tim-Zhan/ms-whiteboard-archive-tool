# MSWB Archive Tool

[简体中文](README.md) ｜ English

Backup, verification, restore and cross-device migration tool for Microsoft Whiteboard (Windows desktop) local data.

Both the GUI and the command line are built on the Python standard library only — no third-party dependencies, no network access. The interface and documentation are bilingual (简体中文 / English), and the app includes a built-in "Guide" tab covering every scenario.

Version 2.5.0 ｜ MIT License

> For step-by-step instructions (13 scenarios: quick start, save archive, restore archive, restore history, create restore point, auto backup & retention, export/import migration pack, reinstall/new PC, upgrade & downgrade, troubleshooting, FAQ, scope & limits) see **[Usage Guide docs/USAGE.en.md](docs/USAGE.en.md)** ([简体中文](docs/USAGE.md)). Download from [Releases](https://github.com/Tim-Zhan/ms-whiteboard-archive-tool/releases).

![Overview](docs/screenshot.png)

![Guide](docs/guide-en.png)

---

## Disclaimer

1. This is third-party open-source software, not affiliated with, authorized by or endorsed by Microsoft Corporation. Microsoft Whiteboard is a trademark of Microsoft Corporation.
2. The tool **directly reads and writes the app's local database (LevelDB)**. Modifying the database directly carries inherent risk: Microsoft does not guarantee that it accepts third-party writes, nor compatibility after upgrades or downgrades.
3. Before every write the tool automatically creates a full-store backup and checks file counts, aborting on mismatch. It also provides two rollback mechanisms: "Restore History" and "Create Restore Point". However, the existence of a backup is not a guarantee of recoverability — **keep multiple independent archives on different drives or network storage**.
4. Confirm that you have the right to process the data before use. Any data loss, corruption, service interruption or other consequence caused by using this tool is borne by the user; the author accepts no liability.
5. This software is provided "AS IS", without warranty of any kind, express or implied. If you do not agree with these terms, do not use it.

Shown once on first launch and not again after acknowledgement. The acknowledgement file is `%LOCALAPPDATA%\MSWB-ArchiveTool\disclaimer-ack.txt`.

---

## 1. Technical Background

The following findings were verified in practice and form the basis of the tool's design.

### 1.1 The app provides no file-level import/export

Verified versions: `Microsoft.Whiteboard 20.11214.5532.0` and `52.10201.5809.0` (UWP, main program `WhiteboardWRT.dll`).

- `AppxManifest.xml` has no `.whiteboard` file association — only the `ms-whiteboard-cmd` and `ms-whiteboard-preview` protocols;
- No `.whiteboard` file read/write path was found in the assemblies;
- Whiteboard data lives in exactly two places: the **app's local store** (LevelDB object store + image assets) and **the cloud** (`WhiteboardApiClient` sync).

### 1.2 The feasible migration form is a full-store snapshot

Because the app exposes no file-level interface, the only way to "export and import back into official Whiteboard" is a full-store snapshot: pack the complete local store and write it back completely on the target device. The tool's "Save Archive / Restore Archive / Export Migration Pack / Import Migration Pack" implement this flow.

The tool **does not** provide "export a single whiteboard to a file and import it as a new whiteboard". The reason is that the app has no such entry point, not that the tool failed to implement it:

- In tests, the lengths of keys for 727,232 objects are only 8 / 24 / 26 bytes — all flat objects; there is no "whiteboard" entity;
- Parent pointers of 450,119 objects point outside the store (involving 25,730 external parent nodes); there is no tree root locally;
- `Settings\settings.dat`, once mounted, contains only two empty keys: `LocalState` / `RoamingState`;
- The `properties` table in `LocalState\*.storage` has 0 rows.

In other words, the metadata "how many whiteboards, what they are called, which objects belong to which" is not in local storage. See section 6.1.

### 1.3 `.whiteboard` files belong to another generation of the product

The file is a Microsoft Fluid container (ODSP snapshot) used by the **web** version at whiteboard.microsoft.com; the UWP desktop app does not read it. `.whiteboard` files synthesized on disk by generators are "format-valid, non-native objects" and are judged as **synthetic** with evidence listed by the "Advanced · Whiteboard Files" tab.

### 1.4 `.zclboard` files

`.zclboard` is the archive format of another whiteboard app (developed by the author of this tool) that follows Microsoft Whiteboard's interaction model and adds an editable SVG round-trip (import SVG, edit, export, re-import). It is unrelated to Microsoft's format: **this tool does not read, back up or convert it**, and only reports how many files were skipped during scans.

---

## 2. Features

Double-click `MSWB存档工具.exe` to start. It opens on the Overview tab with six one-click operations.

| Feature | When to use | Behavior |
|---|---|---|
| **① Save Archive** | Before uninstall, reinstall, migration or major changes | Copies all local data to `Documents\MSWB-存档\<timestamp>`, then verifies and reports the result |
| **② Restore Archive** | After a mistake or reinstall | Lists existing archives (latest by default) → closes the app → backs up current data → writes the archive → asks you to restart the app |
| **③ Export Migration Pack** | Preparing a migration | Packs the latest archive into a `.mswbpack` on the Desktop |
| **④ Import Migration Pack** | Target device | Pick a `.mswbpack`, `.zip` or archive folder → unpack and verify every file → close the app → write to this PC |
| **⑤ Restore History** | When a write result is not as expected | Lists automatic pre-write backups → pick a time point → close the app → back up current data again → replace the store → verify every file |
| **⑥ Create Restore Point** | Before major changes | Immediately copies the current store to `<store>.rollback-<timestamp>`; restorable from ⑤ |
| **Auto backup** | Regular unattended archiving | Enable in "Auto Backup Settings…": Windows Task Scheduler runs a full backup in the background daily at a chosen time or every N hours (1–23); set "archives to keep" (default 10, 0 = unlimited) and the oldest excess archives are pruned after every backup |

The status area shows: number and size of local stores, latest archive, number of restorable history versions, plus the auto-backup status (Off / daily or every N hours · keep N archives · last auto backup time) with an "Auto Backup Settings…" button.

**Progress display**: Save Archive, Restore Archive, Export / Import Migration Pack, Restore History, Create Restore Point, Compatibility Check, pack / unpack, whiteboard rendering, export analysis and store dump all run in the background. The bottom status bar shows the current stage, file index and percentage in real time with a determinate progress bar (prepare → copy / write / verify / compress stage by stage), reaching 100% on completion.

**Pre-write backup is mandatory.** Every operation that modifies the local store (② Restore, ④ Import, ⑤ Restore History) first copies the whole store to `<store>.pre-restore-<timestamp>` and checks file counts; a mismatch aborts without modifying data. Restore operations themselves back up first, so you can roll back step by step.

The other tabs are advanced features: backup & restore details, local store analysis, whiteboard file inspection, and migration pack operations.

### Built-in Guide & Languages

- **Guide tab**: the second tab "Guide" contains step-by-step instructions for 13 scenarios (Quick Start, Save Archive, Restore Archive, Restore History, Create Restore Point, Auto Backup & Retention, Export Migration Pack, Import Migration Pack, Reinstall/Uninstall/New PC, Upgrade & Downgrade, Status & Troubleshooting, FAQ, Scope & Limits). The top of the page diagnoses the current state, suggests the next step, and runs the matching action with one click.
- **Status diagnosis**: the Overview status area also shows advice for the current situation (e.g. "no archive yet → save one first", "the app is running → close it before writing").
- **Languages**: all UI text comes from `mswb_i18n.py`, supporting 简体中文 / English. The first launch picks the language from the system locale; the drop-down at the top right switches at any time and the choice is stored in `%LOCALAPPDATA%\MSWB-ArchiveTool\lang.txt`. CLI output from `doctor` / `check` / `info`, etc. follows the selected language too.
- **Documentation**: `README.md` / `README.en.md` and `docs/USAGE.md` / `docs/USAGE.en.md` are provided in both languages.

### Auto Backup & Retention

- **Scheduled auto backup**: tick "Enable scheduled auto backup" in "Auto Backup Settings…" on the Overview tab and choose "Daily at HH:MM" or "Every N hours (1–23)". Saving registers the Windows Task Scheduler task `MSWB-ArchiveTool-AutoBackup`, which runs a full backup silently in the background at the scheduled time (same content as ① Save Archive: stores + manifest + zip), even when this app window is closed.
- **Retention count**: the same dialog sets "maximum archives to keep" (default 10, range 0–999, 0 = unlimited). The rule applies to both manual and automatic backups: after each successful backup only the latest N archives are kept (folder and same-named zip count as one) and older ones are removed; the archive just created is always protected.
- **Where settings live**: `%LOCALAPPDATA%\MSWB-ArchiveTool\settings.json` (shared with the UI language); the auto-backup log is `auto-backup.log` in the same folder. Turning the switch off and saving removes the scheduled task without deleting existing archives; if you move the program, save the settings again to update the task path.

### Command-line equivalents

```bat
py mswb.py scan
py mswb.py backup -o D:\whiteboard-backup --keep 5
py mswb.py autobackup
py mswb.py verify  "D:\whiteboard-backup\MSWB-Backup-20261212-231910"
py mswb.py mark
py mswb.py rollback --list
py mswb.py pack    "D:\whiteboard-backup\MSWB-Backup-20261212-231910" -o D:\wb.mswbpack
py mswb.py unpack  D:\wb.mswbpack -o D:\wb-unpacked
py mswb.py restore "D:\wb-unpacked\MSWB-Backup-20261212-231910" --yes
```

---

## 3. Reliability

| Capability | Status | Notes |
|---|---|---|
| Full-store backup / verify / restore | Implemented | SHA-256 per file, plus `index.json` presence and readability check; test sample 119 files / 79.7 MB all pass |
| Scheduled auto backup / retention | Implemented | Windows Task Scheduler task `MSWB-ArchiveTool-AutoBackup` (daily at a set time or every 1–23 hours); after each backup the oldest archives beyond the retention count are removed (default 10, 0 = unlimited), the just-created one is always protected |
| Operation progress display | Implemented | Every long-running operation reports staged progress (copy / write / verify / compress / extract / pack / read, etc.); the status bar and progress bar update the percentage live and reach 100% on completion |
| Migration pack pack / unpack | Implemented | 79.7 MB → 23.7 MB; after unpack 119 match / 0 mismatch / 0 missing; per-member extraction rejects absolute paths and `../` entries |
| Automatic pre-write backup | Implemented | Saved as `<store>.pre-restore-<timestamp>`; file counts checked before continuing, abort on mismatch |
| Restore history (⑤ / `rollback`) | Implemented | List backup points → clear target store → write back the whole store → verify per file against the backup. Regression: delete one `.ldb`, append garbage to `CURRENT`, add extra files → after restore 110 files / 110 match / extra files gone; the restore itself backs up first |
| History detection | Implemented | Recognizes `<store>.pre-restore-*`, `.bak-*`, `.rollback-*`, `.failed-*`; backups made for the main and Optimized packages in one operation are merged into one time point; manual restore points are marked separately |
| Create restore point (⑥ / `mark`) | Implemented | Copies then checks file counts; cleans up and errors if incomplete; regression: 110 files written, visible in list, restorable |
| Restore is whole-store replacement | Implemented | Backs up, clears the target store, then writes (test: 110 files / 80 ldb after write, no stale files) |
| Pre-restore integrity verification | Implemented | Verifies SHA-256 against the manifest before writing; missing, extra or mismatching files abort before touching local data |
| Post-write verification | Implemented | Re-checks target files against manifest SHA-256; log prints "Verified: 110/110 byte-identical" |
| Duplicate store copies | Implemented | When a `LocalState` contains a standard `SURFACE-*` store, other non-standard-named LevelDB copies are excluded from backup, restore and restore points; old archives with several same-package folders only restore the one matching the target store name, otherwise abort |
| Follow the app's current store name | Implemented | After reinstall or moving PCs the folder name may change; the tool writes to the target's current name (tests write to `DESKTOP-TEST.50`, not `SURFACE-1234.50` from the archive), keeps main and Optimized packages on the same name, and never misidentifies the backup folder as the target |
| LevelDB store parsing | Implemented | Custom read-only parser (snappy, block, journal); test sample reads 727,232 keys |
| Text and image asset extraction | Best effort | Real text and image assets can be extracted; the store is a generic object store not organized by whiteboard |
| `.whiteboard` container & tree reading | Implemented | Lossless read to JSON; rebuild round-trip identical (test sample 9,692 nodes) |
| `.whiteboard` authenticity check | Implemented (structural evidence) | Four layers: container layout / snapshot / kernel fields / synthetic fingerprints |
| `.whiteboard` rendering | Only files with geometry fields | Native object geometry lives in kernel fields with no public schema |
| SVG → PNG | Implemented | Uses local Edge / Chrome headless rendering |
| SVG → editable ink | Not supported | See 6.3 |

---

## 4. Cross-Device Migration

### 4.1 Verification scope

Migration has three layers; the first two and the third have all been verified in practice:

| Layer | Result | Evidence |
|---|---|---|
| Data transferred completely | Pass | Per-file SHA-256 verification after restore, 110/110 in tests; whole-store replacement leaves no stale files |
| App accepts the data | Pass (tested) | Real machine: ① Save → ③ Export → ④ Import on another PC; whiteboard content matches the source device |
| Original whiteboard content visible after opening | Pass (tested) | Same as above; also holds across versions (20.11214 → 52.10201). Requires the app to be installed and started once on the target device |
| Store folder names are device-bound | Handled | The tool "follows the target's current store name" |

### 4.2 Steps

1. Source PC: run **① Save Archive** → **③ Export Migration Pack**, then transfer the `.mswbpack` on the Desktop to the target PC.
2. Target PC: install Microsoft Whiteboard, **start it once to create local data, then exit completely** (tray icon → Exit, or confirm in Task Manager that no `WhiteboardWRT.exe` process remains).
3. Target PC: run **④ Import Migration Pack**. The log should include:
   - `App currently uses DESKTOP-XXX.50 (archive has SURFACE-1234.50), writing with the current name`
   - `Verified: 110/110 files identical to the archive`
4. Start the app again to confirm the result.

### 4.3 Reading the result

- Log shows "verified x/y, mismatch": disk files were modified by another program (antivirus, sync software). The archive itself is intact; retry.
- Store names match and verification passes, but the app is empty: the app did not read that cache (version difference or cloud overwrite). Data was written, and `<store>.pre-restore-<timestamp>` is kept for recovery at any time.
- At any stage you can return to the pre-operation state with **⑤ Restore History**.

**Design trade-off**: `.storage` at the `LocalState` root is sign-in session state (verified as an empty SQLite database, `properties` table has 0 rows) and is not migrated with the archive. Carrying an old session across devices could put the app in an abnormal signed-in state.

---

## 5. Version Compatibility

### 5.1 Verified versions

Both `20.11214.5532.0` and `52.10201.5809.0` passed the full flow (① Save → ③ Export → cross-device → ④ Import → ⑤ Restore); whiteboard content was normal after migration. Both versions share the same data folder structure and storage format.

Within this version range and in later minor upgrades, as long as the storage layout is unchanged (still a `SURFACE-*.50` LevelDB store under `LocalState`), the tool works. After an app upgrade, run "Compatibility Check" first.

### 5.2 Dependencies and impact

| Feature | Depends on | Behavior after version changes |
|---|---|---|
| Backup / verify / full-store restore / migration pack | File locations and copying | Largely unaffected. Works as long as stores stay under `LocalState\` and package names remain `Microsoft.Whiteboard*` |
| Store folder discovery | Folder names shaped `SURFACE-<digits>.<digits>` | A fallback exists: only when the `LocalState` has no `SURFACE-*` folder are other folders recognized by LevelDB traits, and the check warns "non-standard SURFACE-* name" |
| Store reading (key-value export, object checks) | LevelDB format (public spec, long stable) | Usually unaffected. If the storage engine changes, encryption is enabled or the comparator changes, the check reports a read failure; backup still works via whole-store replacement |
| `.whiteboard` parsing / inspection | Fluid snapshot 0.0.2 | Only affects external files handled in "Advanced · Whiteboard Files"; new formats may be unreadable or judged differently, unrelated to local store backup |
| Cross-version restore | Source version recorded in the archive | Logs a clear notice on mismatch, e.g. `Archive is from Whiteboard 19.0.0, this PC has 20.11214…` |

### 5.3 Advice

- Before upgrading: run ① Save Archive; after upgrading, run "Compatibility Check" and proceed once the readings look normal.
- After upgrading: start the app once to let it migrate its own data before deciding whether to restore an old archive.
- Downgrading: highest risk. Stores written by the new version may not be recognized by the old one. Always run ① Save Archive first; to roll back, use the archive + full-store restore rather than relying on the old version to handle the new store.

---

## 6. Scope and Limitations

### 6.1 Single-whiteboard export/import is not supported

The app's local store is a flat object store without a whiteboard list. Evidence in 1.2: key lengths are only 8 / 24 / 26 bytes, there is no "whiteboard" entity; object parent pointers point outside the store and there is no local tree root; neither `settings.dat` nor `*.storage` holds whiteboard records.

Therefore the metadata "how many whiteboards, their names, which objects belong to which" does not exist locally. Merging objects into the store still makes the app render only the whiteboards it recognizes; it cannot create a second whiteboard. This limitation comes from how the app organizes data, not from implementation difficulty.

To keep the original whiteboard content across devices, the only path is whole-store replacement: **③ Export Migration Pack → ④ Import Migration Pack**.

### 6.2 Merging multiple archives is not supported

For the same reason as 6.1, merged objects would not be recognized as independent whiteboards. The feature was **removed in 2.3.0**: the UI entry, `merge` subcommand and `restore --keep-existing/--prefer` options were all deleted.

### 6.3 SVG cannot be converted to editable ink

1. **The app has no SVG or vector import channel.** The Insert menu supports only pictures, sticky notes, text, shapes, tables, PDF/Word/PPT. SVG must be rasterized to PNG first and inserted as a picture (`mswb svg` provides this).
2. **The app has an "Insert picture → Convert to ink" command** (`Mex_CmdConvertImageToInk`, `FhSqinkFromStream` in the assemblies), but it must be run in the app UI on a selected picture. This tool does not simulate that interaction and makes no guarantee about conversion quality.
3. **Bypassing the app by writing ink objects directly into the store** would require fully parsing the native object record format, cloning existing ink objects, rewriting coordinates and linking new records to their whiteboard. That depends on (a) a complete record grammar and object graph, and (b) a verification loop of closing the app, restarting and manual confirmation for every change — a separate reverse-engineering effort. This tool does not implement it and does not generate unverified "success" results.
4. Native object geometry in `.whiteboard` lives in kernel fields such as `KernelMain`, which have no public schema, so "any `.whiteboard` → vector graphic" is not guaranteed either.

---

## 7. Archive and Migration Pack Structure

```
MSWB-Backup-20261212-231910/
├─ store/
│   ├─ Microsoft.Whiteboard_8wekyb3d8bbwe/SURFACE-1234.50/       (50.8 MB, 80 .ldb files)
│   └─ Microsoft.Whiteboard.Optimized_.../SURFACE-1234.50/       (26.7 MB)
├─ boards/                       .whiteboard files found on disk (kept as-is, not converted)
├─ manifest.json                 per file: source path / size / mtime / SHA-256
├─ index.json                    summary: machine, user, stores, whiteboard list
└─ README.txt                    notes inside the pack
```

- Backup **skips** `LOCK` and `LOG`: the former is the LevelDB lock file, the latter a diagnostic log; neither holds whiteboard data.
- `.mswbpack` is a zip archive (deflate-9) of the structure above, with manifests kept as-is.

---

## 8. Command-line Reference

| Command | Purpose |
|---|---|
| `scan` | Scan local stores and `.whiteboard` files (with initial authenticity check; reports skipped `.zclboard` counts) |
| `backup [-o DIR] [--no-zip] [--keep N]` | Full backup; after it finishes, prunes the oldest archives by the retention count (`--keep 0` disables pruning) |
| `autobackup [--keep N]` | Run one automatic backup: backs up with the saved settings and applies retention (used by Task Scheduler) |
| `verify ARCHIVE` | Verify an archive (folder or zip) |
| `list ARCHIVE` | List archive contents |
| `restore ARCHIVE [--to DIR] --yes [--force] [--as NAME]` | Restore (whole-store replacement); follows the app's current store name by default, `--as` forces a name |
| `mark [--to DIR]` | Create a restore point (copies whole store to `<store>.rollback-<timestamp>`) |
| `rollback [TIMESTAMP] [--list] [--yes] [--force] [--to DIR]` | Restore history; timestamps accept prefix matching (e.g. `20261213`), omitted means the latest |
| `pack ARCHIVE -o X.mswbpack` | Export a migration pack |
| `unpack X.mswbpack [-o DIR]` | Unpack and verify |
| `dump [--store DIR] [-o DIR]` | Export local store as `kv.jsonl.gz` / `texts.txt` / `assets/` |
| `check FILE.whiteboard [-v]` | Inspect: native / synthetic / container-only / corrupt, with evidence |
| `info FILE.whiteboard` | Structural details (nodes, types, media, text) |
| `export FILE.whiteboard [-o DIR]` | Export IR JSON / report / SVG / strings / embedded images |
| `build IR.json -o OUT.whiteboard` | Rebuild from IR (self-checks round-trip consistency) |
| `svg IN.svg [-o OUT.png] [--width/--height]` | Render SVG to PNG |
| `selftest` | Self-test (data sources / LevelDB / round-trip / inspection) |
| `doctor` | Compatibility check: app version, store folder, key count, comparator, log state |

Exit codes: `0` success, `2` verification failed, `4` beyond capability (e.g. no geometry fields to render), `1` other errors.

---

## 9. Format Notes

### 9.1 `.whiteboard` = Fluid ODSP snapshot (JSON)

```json
{ "id": "<container id>",
  "trees": [ { "entries": [ {"path": ".protocol", "type": "tree"},
                             {"path": ".protocol/attributes", "type": "blob", "id": "protocol-attributes"},
                             {"path": "default/.component", "type": "blob", "id": "ds-component"},
                             {"path": "default/root/channels/<ddsId>/header", "type": "blob", "id": "sharedtree"} ] } ],
  "blobs": [ {"id": "...", "encoding": "base64", "content": "<base64>"} ],
  "ops": [] }
```

- `protocol-attributes`: `{branch, minimumSequenceNumber, sequenceNumber, term}`;
- `ds-component`: `{type:"default", snapshotFormatVersion:"0.1"}`;
- `header`: base64 → SharedTree 1.0 snapshot `{version:"0.0.2", currentTree:{definition, identifier, traits, payload}, edits}`;
- root `definition` = `51c58718-47b9-4fe4-ad46-56312f3b9e86`, `traits.schema[0]` is **Board** (`4607a883-8309-4839-9a83-875ccaca7e8d`),
  fields `boardItems` / `paper` / `timer` / `votingSessionInfos` / `size` / `bounds` / `isNotesAttributionEnabled`.

Object type UUIDs (partial): SurItem `e3e204d1…`, SurShape `ff42e2b3…`, SurPlainText `e2eb1352…`,
SurSqink `b411b923…`, SurImg `755697df…`, SurGroup `c04f6a86…`, SurSticker `99746e04…`,
SurList `05fd3a74…`, SurConnector `346f7b83…`, KernelMain `3792af56…`, Shape:Cubic `c48eea6d…`.

### 9.2 Local store = native object store

`%LOCALAPPDATA%\Packages\Microsoft.Whiteboard_8wekyb3d8bbwe\LocalState\SURFACE-1234.50`
(`Microsoft.Whiteboard.Optimized_…` has the same layout, about 26.7 MB):

- 80 `.ldb` + 1 `.log` + a set of `X*` PNG/JPG assets, about 50.8 MB total;
- Keys are 8-byte object ids; values are **records**: binary pointers/fields + a length-prefixed class name at the end,
  e.g. `…\x02\x10styleTableHeader` (`\x10`=16=length of `"styleTableHeader"`), `…\x0b fHasHeaders`;
- Class names show this is the app's **generic object/property store**: `Canvas`, `OSink`, `StrokeSpace`, `StrokeSpaceXY`,
  `OpSelectionLink`, `locsWhiteboardID`, `AllowFluidBoard`, etc. — **not organized as "one whiteboard per file"**;
- The tool therefore only treats it **read-only**: whole-store copy (backup/migration), key-value export, text and image extraction.

---

## 10. Environment & Files

```
MSWB-存档工具/
├─ MSWB存档工具.exe   double-click to run (single file, ~11 MB, no Python needed)
├─ 启动工具.bat       fallback launcher (prefers the exe, then Python)
├─ mswb_gui.py        GUI source (tkinter; Overview + Guide + 4 advanced tabs)
├─ mswb_i18n.py       UI strings, status diagnosis and guide content (简体中文 / English)
├─ mswb.py            core library and CLI source (no third-party dependencies)
├─ README.md          Chinese README ｜ README.en.md  English README
└─ docs/
   ├─ USAGE.md        Chinese usage guide ｜ USAGE.en.md  English usage guide
   ├─ screenshot.png  UI screenshot (Overview)
   ├─ guide.png       UI screenshot (Guide tab, Chinese)
   └─ guide-en.png    UI screenshot (Guide tab, English)
```

- **Normal use: double-click `MSWB存档工具.exe`.** Single-file self-extracting; first launch takes about 2–4 seconds. Unsigned — if Windows warns "Unknown publisher", choose "More info → Run anyway".
- CLI or scripts: `py mswb.py …` (Python 3.8+); the exe only contains the GUI.
- Windows' built-in `python` may lack tkinter's `init.tcl`; use `py` / `pyw` to run the GUI from source.
- Archives are saved to `Documents\MSWB-存档` by default.
- User settings (UI language, auto-backup schedule, retention count, last auto-backup time) live in `%LOCALAPPDATA%\MSWB-ArchiveTool\settings.json`; the auto-backup log is `auto-backup.log` in the same folder.

### Version History

- **2.5.0** | 2026-12-19 — Added operation progress bars, scheduled auto backup and archive retention: all long-running operations (Save / Restore Archive, Export / Import Migration Pack, Restore History, Create Restore Point, Compatibility Check, pack / unpack, whiteboard rendering, export analysis, store dump) now report staged progress, and the bottom status bar and progress bar show the stage, index and percentage live, reaching 100% on completion; the Overview tab gained "Auto Backup Settings…" to enable the Windows Task Scheduler task `MSWB-ArchiveTool-AutoBackup` (daily at a set time or every 1–23 hours, silent full backup in the background) and set the maximum archives to keep (default 10, 0 = unlimited, applies to manual and automatic backups, the just-created archive is protected); the Guide gained an "Auto Backup & Retention" scenario (13 in total); CLI gained `autobackup` and `backup --keep`.
- **2.4.0** | 2026-12-19 — Added built-in guide and bilingual UI: the "Guide" tab covers 12 scenarios (Quick Start, Save Archive, Restore Archive, Restore History, Create Restore Point, Export Migration Pack, Import Migration Pack, Reinstall/New PC, Upgrade & Downgrade, Status & Troubleshooting, FAQ, Scope & Limits); the top of the page diagnoses the current state and suggests and runs the next step; Overview status area gained state advice; all UI strings moved into `mswb_i18n.py` with live 简体中文 / English switching and persisted choice, auto-selected from the system locale on first launch; CLI `doctor` / `check` output follows the language; added `README.en.md`, `docs/USAGE.md`, `docs/USAGE.en.md`.
- **2.3.6** | 2026-12-19 — Fixed edge cases in archive verification and rendering: archive verification now also checks that `index.json` exists and is readable, reporting missing/corrupt index as a problem and aborting import; reading zip archives and unpacking migration packs now extracts member by member, rejecting absolute paths and `../` entries; when a package on the target PC has no `LocalState` folder yet, restore follows the other package's current store name so main and Optimized stores stay consistent; store reading only uses table files still active in `MANIFEST`, ignoring stale `.ldb` files left on disk; failed restore-point creation cleans up restore points made for other packages in the same run; SVG rendering writes to a temp file first and replaces the target PNG on success, never reusing a stale image, and errors immediately if the source is missing; large record values in `dump` get a hex preview; compatibility check runs in a background thread, opening the export folder uses unified error handling, and a failed process check is treated as "still running".
- **2.3.5** | 2026-12-19 — Fixed store detection and restore verification: when a `LocalState` has a standard `SURFACE-*` store, non-standard-named LevelDB copies are no longer treated as local stores; restore verifies SHA-256 per file against the manifest and aborts before touching data on missing, extra or mismatching files; old archives with multiple same-package folders only restore the standard store matching the target name, otherwise abort; rollback checks source folder validity; restore point creation picks the source by newest file time; failed backups clean up partial output and same-second names get a suffix; packing writes a temp file first and failed unpack verification removes the extracted folder; scanning skips already-unpacked archive folders; the UI checks that the app is not running before restoring from advanced tabs too, and preview rendering moved to a background thread.
- **2.3.4** | 2026-12-18 — Fixed restore reliability: missing store folder in the archive aborts restore without touching local data (previously the target store could be emptied); all local stores (main and Optimized) are checked for locks before any write, and a single locked store blocks the whole write; failed manual restore point creation cleans up partial folders; fixed incorrect merging of same-second auto backup and manual restore point; "Open folder" after backup points to the archive itself; updated UI wording and help text.
- **2.3.3** | 2026-12-14 — Unified UI and docs wording as product documentation; removed colloquial phrasing and second-person wording; standardized feature names.
- **2.3.2** | 2026-12-14 — Documented the `.zclboard` format (another whiteboard app by the same author with an editable SVG round-trip); updated in-app help.
- **2.3.1** | 2026-12-14 — Added compatibility test results: Whiteboard `52.10201.5809.0` passed cross-device migration and backup verification, same storage layout as `20.11214`; rewrote in-app help for end users.
- **2.3.0** | 2026-12-14 — **Removed archive merging**: the local store has no whiteboard list or tree root, so merged objects would not be displayed. Removed the UI entry, `merge` subcommand and `restore --keep-existing/--prefer`; the Overview tab offers six operations.
- **2.2.1** | 2026-12-14 — Corrected the positioning of ⑤ merge: only claims object union, no longer implies creating independent whiteboards; updated UI, dialogs and docs.
- **2.2.0** | 2026-12-14 — Added one-click rollback, manual restore points, `rollback` / `mark` subcommands and first-run disclaimer; mandatory pre-write backup with file count check, rollback itself backs up first; failed backup cleans up intermediates and aborts.
- **2.1.0** | 2026-12-13 — Merge rewritten to create a new log and update MANIFEST, compatible with missing `.log`, truncated logs and stale logs; ④ accepts an archive folder directly; ② lists merged archives.
- **2.0.0** | 2026-12-13 — Added exe packaging; restore follows the app's current store name automatically.
