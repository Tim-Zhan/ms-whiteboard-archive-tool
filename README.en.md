# MSWB Archive Tool

English ｜ [简体中文](README.md) ｜ [Download Latest](https://github.com/Tim-Zhan/ms-whiteboard-archive-tool/releases/latest) ｜ [Usage Guide](docs/USAGE.en.md)

Backup, verification, restore, merge and cross-device migration tool for Microsoft Whiteboard (Windows desktop) local data.

One `.exe`, double-click to run — no Python needed, no network access. The interface, built-in guide and documentation are available in English and 简体中文; the in-app "Guide" tab suggests the next step based on the current state and covers 14 scenarios.

Version 2.6.5 ｜ [MIT License](LICENSE)

> For step-by-step instructions, see the **[Usage Guide docs/USAGE.en.md](docs/USAGE.en.md)** ([简体中文](docs/USAGE.md)).

## Contents

- [Download & Install](#download--install)
- [Screenshots](#screenshots)
- [Disclaimer](#disclaimer)
- [1. Why Whole-Store Backup Only](#1-why-whole-store-backup-only)
- [2. Features](#2-features)
- [3. Reliability & Protections](#3-reliability--protections)
- [4. Cross-Device Migration](#4-cross-device-migration)
- [5. Version Compatibility](#5-version-compatibility)
- [6. Scope & Limitations](#6-scope--limitations)
- [7. Archive & Migration Pack Layout](#7-archive--migration-pack-layout)
- [8. Command-Line Reference](#8-command-line-reference)
- [9. Format Notes](#9-format-notes)
- [10. Files & Daily Use](#10-files--daily-use)
- [Version History](#version-history)

---

## Download & Install

- Get the latest `MSWB-archive-tool-vX.Y.Z.exe` from [Releases](https://github.com/Tim-Zhan/ms-whiteboard-archive-tool/releases/latest) (about 11 MB, single file, double-click to run, no Python needed).
- The program is unsigned. If Windows warns "Unknown publisher", choose "More info → Run anyway".
- On first launch a one-time notice and disclaimer is shown; after acknowledging it, the "Overview" tab opens.
- **Official installer backup**: if Microsoft Whiteboard is broken or you want to return to the official version, the [v2.1.0 Release](https://github.com/Tim-Zhan/ms-whiteboard-archive-tool/releases/tag/v2.1.0) includes Microsoft's official installer `Microsoft.Whiteboard_20.11214.5532.AppxBundle` (154 MB, unmodified, carrying Microsoft's signature). Uninstall the current app and double-click the package to install; if nothing happens, install "App Installer" from the Microsoft Store first. The file is copyrighted by Microsoft and kept here only as a backup.

## Screenshots

English UI ([中文界面截图](README.md#界面截图)):

![Overview](docs/screenshot-en.png)

![Guide tab](docs/guide-en.png)

![Merge Archives tab](docs/merge-en.png)

---

## Disclaimer

1. This is third-party open-source software, not affiliated with, authorized by or endorsed by Microsoft Corporation. Microsoft Whiteboard is a trademark of Microsoft Corporation.
2. The tool **directly reads and writes the app's local database (LevelDB)**. Modifying the database directly carries inherent risk: Microsoft does not guarantee that it accepts third-party writes, nor compatibility after upgrades or downgrades.
3. Before every write the tool automatically creates a full-store backup and checks file counts, aborting on mismatch. It also provides two rollback mechanisms: "Restore History" and "Create Restore Point". However, the existence of a backup is not a guarantee of recoverability — **keep multiple independent archives on different drives or network storage**.
4. Confirm that you have the right to process the data before use. Any data loss, corruption, service interruption or other consequence caused by using this tool is borne by the user; the author accepts no liability.
5. This software is provided "AS IS", without warranty of any kind, express or implied. If you do not agree with these terms, do not use it.

Shown once on first launch and not again after acknowledgement. The acknowledgement file is `%LOCALAPPDATA%\MSWB-ArchiveTool\disclaimer-ack.txt`.

---

## 1. Why Whole-Store Backup Only

Microsoft Whiteboard has no "export one whiteboard to a file / import a whiteboard from a file" entry, and its local data is not stored as one file per whiteboard. The facts below were verified in practice — they are the reason this tool works with whole-store snapshots only.

### 1.1 The app has no file-level import/export

Verified versions: `Microsoft.Whiteboard 20.11214.5532.0` and `52.10201.5809.0`.

- The app registers no `.whiteboard` file association — only the `ms-whiteboard-cmd` and `ms-whiteboard-preview` protocols;
- No code path in the app reads or writes `.whiteboard` files;
- Whiteboard data exists in exactly two places: the **local app data folder** (LevelDB object store + image assets) and **Microsoft's cloud** (synced when the app is online).

### 1.2 A full-store snapshot is the unit of migration; since 2.6.0 two archives can be merged

Because the app exposes no file-level entry, "export whiteboard data and import it back into the official app" can only be done store-wide: save the complete local data, and write the complete data back when needed. "Save Archive / Restore Archive / Export Migration Pack / Import Migration Pack" implement exactly that flow.

Since 2.6.0 the tool can also **merge** two local libraries of the same version (`20.11214.x`) into one ("Merge Archives" tab / `mswb merge`). The whiteboard list lives inside the `SURFACE-159.50` LevelDB store on two linked-list pages: the gallery row chain (page `0x1c63b4`, each row node is one gallery card) and the whiteboard record chain (page `0x1c6404`); every node points via 8-byte object IDs to its board's metadata, GUID, edit time and content objects. Merging takes one archive as the base, adds the objects, missing edges and indices unique to the other, and re-wires both chains. When both archives come from the same PC / same base library (same-origin, detected automatically since v2.6.4) objects are revived in place without remapping, and the shared storage-engine bucket chains of both sides are spliced into one complete chain; when they come from different PCs / installations (different-origin) objects that share an ID but differ in content are moved to a fresh ID range with all pointers rewritten. The merged gallery lists every whiteboard from both sides, each opens with its own content (ink, text, ...) and every card deletes cleanly — verified in the official app. Since v2.6.5, before writing the merged library the tool also recomputes every GUID reference-count object (`GUID16 + varint(count) + kind + payload`) from the actual references in the whole store, so deleting down to the last card — or deleting everything — no longer crashes.

Limits: single-whiteboard export/import is still not supported (the app has no such entry); if both archives edited the same base whiteboard differently, Archive A (base) wins, and per-object merging of edits to one whiteboard is not attempted. Archives in the older layout (saved under 52.x) are rejected with a hint: open that library once in the installed Whiteboard and create or edit a whiteboard — the app upgrades it to the current layout automatically.

### 1.3 `.whiteboard` files belong to the web version

`.whiteboard` is a Microsoft Fluid container (ODSP snapshot) used by **web** Whiteboard at whiteboard.microsoft.com; the desktop app does not read it. `.whiteboard` files produced on disk by other generators are "format-valid, non-native objects"; the tool judges them **synthetic** on the "Advanced · Whiteboard Files" tab and lists the evidence.

### 1.4 `.zclboard` files

`.zclboard` is the archive format of another whiteboard app (developed by the author of this tool) that follows Microsoft Whiteboard's interaction model and adds an editable SVG round-trip (import SVG, edit, export, re-import). It is unrelated to Microsoft's format: **this tool does not read, back up or convert it**, and only reports how many files were skipped during scans.

---

## 2. Features

Double-click `MSWB存档工具.exe` to start. It opens on the Overview tab with seven common operations.

| Feature | When to use | What it does |
|---|---|---|
| **① Save Archive** | Before uninstall, reinstall, migration or major changes | Copies all local data to `Documents\MSWB-存档\<timestamp>`, then verifies and reports the result |
| **② Restore Archive** | After a mistake or reinstall | Lists existing archives (latest by default) → closes the app → backs up current data → writes the archive → asks you to restart the app |
| **③ Export Migration Pack** | Preparing a migration | Packs the latest archive into a `.mswbpack` on the Desktop |
| **④ Import Migration Pack** | Target PC | Pick a `.mswbpack`, `.zip` or archive folder → unpack and verify every file → close the app → write to this PC |
| **⑤ Restore History** | When a write result is not as expected | Lists automatic pre-write backups → pick a time point → close the app → back up current data again → replace the store → verify every file |
| **⑥ Create Restore Point** | Before major changes | Immediately copies the current store to `<store>.rollback-<timestamp>`; restorable from ⑤ |
| **⑦ Merge Two Archives** | You want the whiteboards of two PCs / two archives together | Uses your current Whiteboard data as the base → pick the other archive (zip / migration pack / folder) → merges → asks whether to write to Whiteboard now (current library backed up first). Only one archive to pick and a couple of confirmations; or use the "Merge Archives" tab to pick both archives and only generate a new library |
| **Auto backup** | Regular unattended archiving | Enable in "Auto Backup Settings…": Windows Task Scheduler runs a full backup in the background on a chosen schedule — every N days (1–365), every N weeks (1–52) on a weekday, or every N months (1–12) on day 1–28 — at a set time; set "archives to keep" (default 10, 0 = unlimited) and the oldest excess archives are pruned after every backup |

The status area shows: number and size of local stores, latest archive, number of restorable history versions, and the auto-backup status (Off / every N days, weekday or day of month with run time · keep N archives · last auto backup time) with an "Auto Backup Settings…" button.

### Merge Two Archives (new in 2.6.0)

The easiest way is **⑦ Merge Two Archives** on the Overview tab: your current Whiteboard data is used as the base automatically, you only pick the other archive, and after merging the tool asks whether to write the result to Whiteboard right away. To pick both archives yourself (for example merging two old archives), use the "Merge Archives" tab:/n/nThe "Merge Archives" tab combines two independently used Whiteboard libraries (for example two PCs, or an older archive and the current library) into one:

| Step | What it does |
|---|---|
| Pick Archive A (base) / Archive B (to merge in) | Each can be a backup archive folder or zip created by this tool, a migration pack (`.mswbpack`), or a `SURFACE-159.50` store folder under `LocalState` |
| "Output to" | Where the merged library is written (leave empty for `Documents\MSWB-存档\MSWB-Merged-<time>`) |
| "Start Merge" | Creates a new complete local library; neither input archive is modified. The log first states whether this is a same-origin in-place revival or a different-origin remap-and-isolate merge, then lists the revived skeleton / remapped objects, the bucket-chain splice result, the merged gallery row chain and the read-back verification |
| "Write to Whiteboard…" | Saves the current library as `<store>.pre-restore-<timestamp>` first, then writes the merged library; reopen Whiteboard and the gallery lists all whiteboards from both sides |

Command-line equivalent: `py mswb.py merge ARCHIVE_A ARCHIVE_B -o OUTDIR [--apply --yes]`.

**Progress display**: Save Archive, Restore Archive, Export / Import Migration Pack, Restore History, Create Restore Point, Compatibility Check, pack / unpack, whiteboard rendering, export analysis and store dump all run in the background. The bottom status bar shows the current stage, file index and percentage in real time with a progress bar, reaching 100% on completion.

**Pre-write backup is mandatory.** Every operation that modifies the local store (② Restore, ④ Import, ⑤ Restore History) first copies the whole store to `<store>.pre-restore-<timestamp>` and checks file counts; a mismatch aborts without modifying data. Restore operations themselves back up first, so you can roll back step by step.

The other five tabs cover the remaining features: Merge Archives, backup & restore details, local store analysis, whiteboard file inspection, and migration pack operations.

### Built-in Guide & Languages

- **Guide tab**: the second tab "Guide" contains step-by-step instructions for 14 scenarios ([Quick Start](docs/USAGE.en.md#1-quick-start), [Save Archive](docs/USAGE.en.md#2-save-archive-routine-backup), [Restore an Archive](docs/USAGE.en.md#3-restore-an-archive), [Restore History](docs/USAGE.en.md#4-restore-history-roll-back), [Create a Restore Point](docs/USAGE.en.md#5-create-a-restore-point), [Auto Backup & Retention](docs/USAGE.en.md#6-auto-backup--retention), [Export Migration Pack](docs/USAGE.en.md#7-export-migration-pack-source-pc), [Import Migration Pack](docs/USAGE.en.md#8-import-migration-pack-target-pc), [Merge Two Archives](docs/USAGE.en.md#14-merge-two-archives), [Reinstall / Uninstall / New PC](docs/USAGE.en.md#9-reinstall--uninstall--new-pc), [App Upgrade & Downgrade](docs/USAGE.en.md#10-app-upgrade--downgrade), [Status & Troubleshooting](docs/USAGE.en.md#11-status--troubleshooting), [FAQ](docs/USAGE.en.md#12-faq), [Scope, Limits & Safety](docs/USAGE.en.md#13-scope-limits--safety)). The top of the page diagnoses the current state, suggests the next step, and runs the matching action with one click.
- **Status advice**: the Overview status area also suggests the next step for the current situation (e.g. "no archive yet → save one first", "the app is running → close it before writing").
- **Languages**: the interface supports English / 简体中文, picked from the system language on first launch; the drop-down at the top right switches at any time and remembers the choice (`%LOCALAPPDATA%\MSWB-ArchiveTool\lang.txt`). Command-line output from `doctor` / `check` / `info`, etc. follows the selected language too.
- **Documentation**: [README.en.md](README.en.md) / [README.md](README.md) and [docs/USAGE.en.md](docs/USAGE.en.md) / [docs/USAGE.md](docs/USAGE.md) are provided in both languages.

### Auto Backup & Retention

- **Scheduled auto backup**: tick "Enable scheduled auto backup" in "Auto Backup Settings…" on the Overview tab, then choose the interval and run time (HH:MM):
  - **Daily**: every N days (1–365; 1 = every day);
  - **Weekly**: every N weeks (1–52) on a weekday (Monday–Sunday);
  - **Monthly**: every N months (1–12) on day D (1–28, so the day exists in every month).
  Saving registers the Windows Task Scheduler task `MSWB-ArchiveTool-AutoBackup`, which runs a full backup silently in the background at the scheduled time (same content as ① Save Archive: stores + manifest + zip), even when this app window is closed.
- **Retention count**: the same dialog sets "maximum archives to keep" (default 10, range 0–999, 0 = unlimited). The rule applies to both manual and automatic backups: after each successful backup only the latest N archives are kept (folder and same-named zip count as one) and older ones are removed; the archive just created is always protected.
- **Where settings live**: `%LOCALAPPDATA%\MSWB-ArchiveTool\settings.json` (shared with the UI language); the auto-backup log is `auto-backup.log` in the same folder. Turning the switch off and saving removes the scheduled task without deleting existing archives; if you move the program folder, save the settings again so the task points to the new path.

### Command-Line Equivalents

Every GUI feature is also available from the command line, which is handy for batch or scheduled use:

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
py mswb.py merge   "D:\ArchiveA" "D:\ArchiveB" -o D:\merged --apply --yes
```

See [8. Command-Line Reference](#8-command-line-reference) for the complete list.

---

## 3. Reliability & Protections

| Capability | Status | What it means for you |
|---|---|---|
| Full-store backup / verify / restore | Supported | SHA-256 per file, plus a check that the index file `index.json` exists and is readable |
| Scheduled auto backup / retention | Supported | Windows Task Scheduler task `MSWB-ArchiveTool-AutoBackup` runs a backup every 1–365 days, every 1–52 weeks on a weekday, or every 1–12 months on day 1–28; after each backup the oldest archives beyond the keep limit are removed (default 10, 0 = unlimited), and the archive just created is never removed |
| Operation progress display | Supported | Save, restore, export / import, restore history, create restore point, compatibility check, pack / unpack, whiteboard rendering, export analysis and store dump run in the background; the bottom status bar and progress bar show the stage, file index and percentage live |
| Migration pack pack / unpack | Supported | Compresses the whole archive into one `.mswbpack` (an ~80 MB archive becomes ~24 MB); unpacking verifies every file and rejects entries with absolute paths or `../` |
| Merge two archives | Supported | Two same-version (20.11214.x) local stores → one: same-origin in-place revival + bucket-chain splice (remap-and-isolate for different-origin) + gallery row-chain / record-chain re-wiring; merging only writes a new library and never modifies the inputs; verified in the official app: the gallery lists all cards from both sides, each opens with its content, any card deletes cleanly, and the library reopens / merges again normally afterwards |
| Automatic pre-write backup | Mandatory | Before any write, current data is saved as `<store>.pre-restore-<timestamp>` and file counts are checked; a mismatch aborts without touching data |
| Restore History (⑤) | Supported | Lists points in time saved before each write; picking one restores the whole store and verifies every file; current data is backed up first again, so you can step back repeatedly |
| Automatic backup point detection | Supported | Recognizes `<store>.pre-restore-*`, `.bak-*`, `.rollback-*`, `.failed-*`; backups made for the main and Optimized packages in one operation are merged into one point; manual restore points are marked separately |
| Create Restore Point (⑥) | Supported | Immediately copies current data to `<store>.rollback-<timestamp>` and checks file counts; incomplete copies are removed and reported; pick it later in ⑤ |
| Restore is whole-store replacement | Supported | The target store is cleared before writing, so no stale files remain |
| Pre-restore integrity check | Supported | Before writing, every file's SHA-256 is checked against the manifest; missing, extra or mismatching files abort before local data is touched |
| Post-write per-file verification | Supported | After writing, every file is checked against the manifest again; the log shows "Verified: N/N byte-identical" |
| Duplicate store copies | Supported | When a `LocalState` already has a standard `SURFACE-*` store, other non-standard-named LevelDB copies are not used for backup, restore or restore points; old archives with several same-package folders only restore the standard one matching the target store name, otherwise the operation aborts |
| Follow the app's current store name | Supported | After a reinstall or moving PCs the store folder name may change; the tool writes using the name the target app currently uses, keeping the main and Optimized packages consistent |
| Local store analysis | Supported (read-only) | Built-in read-only parser for LevelDB key-values, text and image assets; the store is never modified |
| Text and image asset extraction | Best effort | Text and image assets can be extracted; the store is a generic object store, not organized by whiteboard |
| `.whiteboard` reading & rebuild | Supported | Lossless read to JSON; rebuilding keeps the content identical |
| `.whiteboard` authenticity check | Supported | Judges native / synthetic / empty shell / corrupt from four layers: container layout, snapshot, kernel fields and synthetic fingerprints |
| `.whiteboard` preview rendering | Only files with geometry | Native object geometry has no public format description |
| SVG → PNG | Supported | Renders to a high-resolution image with the local Edge / Chrome in headless mode |
| SVG → editable ink | Not supported | See [6.3](#63-svg-cannot-be-converted-to-editable-ink) |

---

## 4. Cross-Device Migration

### 4.1 What is migrated and how it was verified

Migration preserves the complete local data and has been verified on three levels:

| Level | Result | Evidence |
|---|---|---|
| Data transferred completely | Pass | After restore, every file is checked against the manifest by SHA-256 — 110/110 identical in practice; whole-store replacement leaves no stale files |
| The app accepts the data | Pass (tested on real PCs) | ① Save on one PC → ③ Export → ④ Import on another PC; whiteboard content matches the source PC |
| Original whiteboard content visible after opening | Pass (tested on real PCs) | Same as above; also holds across versions (20.11214 → 52.10201). The target PC must have the same app installed and started once |

Store folder names are tied to the device; the tool automatically follows the store name the target PC currently uses, so no manual renaming is needed.

### 4.2 Steps

1. Source PC: run **① Save Archive** → **③ Export Migration Pack**, then transfer the `.mswbpack` on the Desktop to the target PC.
2. Target PC: install Microsoft Whiteboard, **start it once to create local data, then exit completely** (tray icon → Exit, or confirm in Task Manager that no `WhiteboardWRT.exe` process remains).
3. Target PC: run **④ Import Migration Pack**. The log should include:
   - `App currently uses DESKTOP-XXX.50 (archive has SURFACE-1234.50), writing with the current name`
   - `Verified: 110/110 files identical to the archive`
4. Start the app again to confirm the result.

### 4.3 Reading the result

- The log shows "verified x/y, mismatch": disk files were modified by another program (antivirus, sync software). The archive itself is intact; pause sync/protection and retry.
- Store names match and verification passes, but the app is empty: the app did not read that cache (version difference or cloud overwrite). Data was written and `<store>.pre-restore-<timestamp>` is kept for recovery at any time.
- At any stage you can return to the pre-operation state with **⑤ Restore History**.

**About the sign-in state**: `.storage` at the `LocalState` root is sign-in session state (an empty database in practice) and is not migrated with the archive. Carrying an old session across devices could put the app in an abnormal signed-in state, so it is intentionally left out.

---

## 5. Version Compatibility

### 5.1 Verified versions

Both `20.11214.5532.0` and `52.10201.5809.0` passed the complete flow (① Save → ③ Export → cross-device → ④ Import → ⑤ Restore); whiteboard content was normal after migration. Both versions share the same data folder structure and storage format.

Within this range and in later minor upgrades, the tool keeps working as long as the storage layout is unchanged (still a `SURFACE-*.50` LevelDB store under `LocalState`). After an app upgrade, run "Compatibility Check" first.

### 5.2 Dependencies and what happens after version changes

| Feature | Depends on | Behavior after version changes |
|---|---|---|
| Backup / verify / full-store restore / migration pack | File locations and copying | Largely unaffected. Works as long as stores stay under `LocalState\` and package names remain `Microsoft.Whiteboard*` |
| Store folder discovery | Folder names shaped `SURFACE-<digits>.<digits>` | If naming changes, a fallback exists: only when the `LocalState` has no `SURFACE-*` folder are other folders recognized by LevelDB traits, and the check reports "non-standard SURFACE-* name" |
| Store reading (key-value export, object checks) | LevelDB format (public spec, long stable) | Usually unaffected. If the storage engine changes, encryption is enabled or the comparator changes, the check reports a read failure; backup and whole-store restore still work |
| `.whiteboard` parsing / inspection | Fluid snapshot 0.0.2 | Only affects external files handled on the "Advanced · Whiteboard Files" tab; new formats may be unreadable or judged differently, unrelated to local store backup |
| Cross-version restore | Source version recorded in the archive | Logs a clear notice on mismatch, e.g. `Archive is from Whiteboard 19.0.0, this PC has 20.11214…` |

### 5.3 Advice

- Before upgrading: run ① Save Archive. After upgrading, run "Compatibility Check" and proceed once the readings look normal.
- After upgrading: start the app once to let it migrate its own data before deciding whether to restore an old archive.
- Downgrading: highest risk. Stores written by the new version may not be recognized by the old one. Always run ① Save Archive first; to roll back, use the archive + full-store restore rather than relying on the old version to handle the new store.

---

## 6. Scope & Limitations

### 6.1 Single-whiteboard export/import is not supported

The app's local data is one LevelDB object store: each whiteboard's objects cross-reference library-level structures, indices and chains (gallery row chain, whiteboard record chain), and the app offers no single-whiteboard export/import entry. A single whiteboard therefore cannot be exported to a file and imported back. To keep the original content across devices use whole-store replacement (**③ Export Migration Pack → ④ Import Migration Pack**); to combine the whiteboards of two archives into one, use the merge feature in [6.2](#62-merging-two-archives-supported-since-260).

### 6.2 Merging two archives (supported since 2.6.0)

The "Merge Archives" tab / `mswb merge` combines two independently used archives into one. In the merged library, the Microsoft Whiteboard gallery lists all whiteboards from both sides, each with its original content (ink, text, ...), openable and editable.

- **Inputs**: backup archive folder / zip, migration pack `.mswbpack`, or a `SURFACE-159.50` store folder under `LocalState`; neither input is modified.
- **Requirement**: both archives must use the same layout generation (current `20.11214.x`); an archive in the older layout (saved under `52.x`) is rejected with a hint — open it once in the installed Whiteboard, create or edit a whiteboard so the app upgrades it, save it, then merge.
- **Rules (since v2.6.4 two modes are detected automatically)**:
  - **Same-origin archives** (same PC / same base library; every shared-ID GUID object has the same GUID): in-place revival, no remapping. The base is kept as is; objects, missing edges and 24-byte indices unique to Archive B are added unchanged (same-key conflicts keep the base version); a board deleted from the base but still alive in B gets its row / column / record skeleton objects overwritten in place with B's live versions and is re-linked into the gallery row chain and record chain; the shared storage-engine bucket chains (57-byte bucket heads + 65-byte entry chain) are spliced into one complete union chain so every card deletes cleanly. One board (same row metadata GUID) is kept only once. v2.6.3 remapped all same-ID/different-content objects, which corrupted the store page index slot table and made the app crash when deleting a card; v2.6.4 drops that approach.
  - **Different-origin archives** (different PCs / installations; shared-ID GUID objects have different GUIDs): the v2.6.3 remap-and-isolate merge — objects that share an ID with the base but differ in content are moved to a fresh ID range with every pointer rewritten, including the few low-ID objects inside B's gallery-card dependency closure that collide with A; then both chains are re-wired. B's first row counts as a duplicate of an A card only when it is the very same row object already on A's row chain; otherwise it is linked as a genuine new card.
  - Both modes rewrite the row chain in the official layout (anchor `0x1c63d7` `[7]`=head; each row `[7]`=prev, `[8]`=next; the tail is the only 73-byte short node, `[8]`=record) and the record chain (head `0x1c6905` `[8]`=newest, `[9]`=oldest; newest 73 bytes, others 81 bytes), and refresh the header holder count and watermark; B's 26-byte store-level edges are added only for keys the base does not have.
  - **Reference-count recalibration (v2.6.5)**: before writing, every GUID reference-count object (object ID ending in `2`, `>= 0x1000`) has its `varint(count)` rewritten to the number of 8-byte aligned slots across the whole store that point to it (counts >= 128 grow by one byte; the `0x7FFFFFFF` sentinel is left untouched). Older merged libraries kept the stale single-side count, so deleting the last remaining card released shared objects early and the app threw `access to the deleted pobj` and failed fast; after recalibration deleting to zero and reopening both work.
- **Limit**: if both sides edited the same base whiteboard differently, Archive A (base) wins; per-object merging of edits to one whiteboard is not attempted.
- **Writing to this PC**: as with restore, the current library is first saved as `<store>.pre-restore-<timestamp>` and then replaced, so "⑤ Restore History" can always roll back.

### 6.3 SVG cannot be converted to editable ink

1. **The app has no SVG or vector import channel.** The Insert menu supports only pictures, sticky notes, text, shapes, tables, PDF/Word/PPT. SVG must first be converted to PNG and inserted as a picture (`mswb svg` does the conversion).
2. **The app has an "Insert picture → Convert to ink" command**, but it must be triggered manually in the app on a selected picture. This tool does not simulate that step and makes no promise about the conversion result.
3. **Writing ink objects directly into the local store, bypassing the app**: this would require fully parsing the app's private object record format, cloning existing ink objects, rewriting coordinates and attaching new records to the right whiteboard — and every change would need closing the app, restarting and manual confirmation. That is beyond the scope of this tool. It does not offer the feature and does not fabricate unverified "success" results.
4. Native object geometry in `.whiteboard` lives in kernel fields such as `KernelMain`, which have no public format description, so the tool also does not promise "any `.whiteboard` → vector graphic".

---

## 7. Archive & Migration Pack Layout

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

## 8. Command-Line Reference

| Command | Purpose |
|---|---|
| `scan` | Scan local stores and `.whiteboard` files (with initial authenticity check; reports skipped `.zclboard` counts) |
| `backup [-o DIR] [--no-zip] [--keep N]` | Full backup; after it finishes, prunes the oldest archives by the retention count (`--keep 0` disables pruning) |
| `autobackup [--keep N]` | Run one automatic backup: backs up with the saved settings and applies retention (used by Task Scheduler) |
| `verify ARCHIVE` | Verify an archive (folder or zip) |
| `list ARCHIVE` | List archive contents |
| `restore ARCHIVE [--to DIR] --yes [--force] [--as NAME]` | Restore (whole-store replacement); follows the app's current store name by default, `--as` forces a name |
| `merge A B [-o DIR] [--apply --yes] [--to DIR] [--force]` | Merge two archives: A base, B merged in (each a backup archive / zip / migration pack / store folder); `--apply --yes` writes the result to this PC after backing up the current library |
| `mark [--to DIR]` | Create a restore point (copies the whole store to `<store>.rollback-<timestamp>`) |
| `rollback [TIMESTAMP] [--list] [--yes] [--force] [--to DIR]` | Restore History; timestamps accept prefix matching (e.g. `20261213`), omitted means the latest |
| `pack ARCHIVE -o X.mswbpack` | Export a migration pack |
| `unpack X.mswbpack [-o DIR]` | Unpack and verify |
| `dump [--store DIR] [-o DIR]` | Export the local store as `kv.jsonl.gz` / `texts.txt` / `assets/` |
| `check FILE.whiteboard [-v]` | Judge: native / synthetic / empty shell / corrupt, with evidence |
| `info FILE.whiteboard` | Structure details (nodes, types, media, text) |
| `export FILE.whiteboard [-o DIR]` | Export IR JSON / report / SVG / strings / embedded images |
| `build IR.json -o OUT.whiteboard` | Rebuild from IR (self-checks round-trip consistency) |
| `svg IN.svg [-o OUT.png] [--width/--height]` | Render SVG to PNG |
| `selftest` | Self-test (data sources / LevelDB / round-trip / inspection) |
| `doctor` | Compatibility check: app version, store folder, key count, comparator, log status |

Exit codes: `0` success, `2` verification failed, `4` beyond capability (e.g. no geometry to render), `1` other errors.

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
- The tool therefore only treats it **read-only**: whole-store copy (backup / migration), key-value export, text and image asset extraction.

---

## 10. Files & Daily Use

```
MSWB-存档工具/
├─ MSWB存档工具.exe   main program, double-click to run (single file, ~11 MB, no Python needed)
├─ 启动工具.bat       fallback launcher (starts the exe first, otherwise tries Python)
├─ mswb_gui.py        GUI program (tkinter)
├─ mswb_i18n.py       UI strings, status diagnosis and guide content (English / 简体中文)
├─ mswb.py            core features and command-line program
├─ README.md          Chinese README ｜ README.en.md  English README
└─ docs/
   ├─ USAGE.md        Chinese usage guide ｜ USAGE.en.md  English usage guide
   ├─ screenshot.png    UI screenshot (Overview, Chinese)
   ├─ screenshot-en.png UI screenshot (Overview, English)
   ├─ guide.png         UI screenshot (Guide tab, Chinese)
   └─ guide-en.png      UI screenshot (Guide tab, English)
```

- **Daily use: double-click `MSWB存档工具.exe`.** Single-file program; the first launch takes about 2–4 seconds. Unsigned — if Windows warns "Unknown publisher", choose "More info → Run anyway".
- With Python 3.8 or newer installed, you can also run `py mswb.py …` from the command line; the exe contains the GUI only.
- Archives are saved to `Documents\MSWB-存档` by default.
- Settings (UI language, auto-backup schedule, retention count, last auto-backup time) live in `%LOCALAPPDATA%\MSWB-ArchiveTool\settings.json`; the auto-backup log is `auto-backup.log` in the same folder.

### Version History

Installers for every version are on [Releases](https://github.com/Tim-Zhan/ms-whiteboard-archive-tool/releases).

- **2.6.5** | 2026-12-22 — Fixed the crash when deleting down to the last remaining card in a merged library: shared GUID reference-count objects kept a stale single-side count, so deleting the last card made the app release shared objects early while live objects / indices still referenced them, raising the .NET Native exception `access to the deleted pobj` and failing fast. Before writing, the merge now recomputes every GUID reference-count object from the actual references in the whole store (proper varint encoding, growing automatically when the count reaches 128; the `0x7FFFFFFF` sentinel is preserved), for both in-place same-origin and remap-and-isolate different-origin paths. Verified in the official app: the canonical merged library lists 3 cards with correct distinct content (base / 23:23 / 12/14), deleting down to 1 card, deleting that last card, and deleting to 0 never crash; reopening a 1-card library works, reopening a 0-card library works (the app creates a blank card), deleting one card and merging with B again revives all 3 cards and deletes cleanly again; all 3 same-origin and 3 different-origin regression outputs have consistent reference counts and open normally.
- **2.6.4** | 2026-12-20 — Fixed Whiteboard crashing when deleting a card after a merge (`WhiteboardWRT+0x78bdad`, null pointer): same-origin archives are no longer remapped but revived in place — the base is kept as is, objects / edges / indices unique to B are added unchanged, boards deleted from the base but still alive in B are revived, and the shared storage-engine bucket chains of both sides are spliced into one complete chain (keeping only one side left the other side's card unable to find its index entry when deleted; the splice handles chains that share tail nodes after a deletion, with no duplicates and no cycles). The row chain is rewritten in the official layout (each row `[7]`=prev, `[8]`=next; the tail is the only 73-byte short node); different-origin archives still use the remap-and-isolate merge. Verified in the official app: a base with 1 card plus another archive with 2 cards merges into a gallery listing all 3 cards, each opens with the right content, deleting any card never crashes, and reopening after a deletion or merging the post-deletion library with the original archive again (the 3 cards come back) all work; same-origin / different-origin regression samples all pass.
- **2.6.2** | 2026-12-20 — Fixed Whiteboard crashing on launch after a merge: v2.6.1 also wrote Archive B's 26-byte store-level edges into the merged library, which conflicted with the base graph and made the app exit at startup; now only B's objects and 24-byte indices are merged. Also fixed two merge-correctness bugs: after the base library was deleted and rebuilt, B's first row is a real card but used to be discarded as a "copy of the base board" (one card missing); and low-ID objects in B's card dependency closure that collide with A (e.g. a row node sharing an ID with an A record-page node) were not remapped and pointed at the wrong objects. The first row is now deduplicated only when it is the very same row object on A's chain. Verified in the official app: the gallery lists every card, each opens with complete, editable content; regression samples (backup+backup, old-layout+old-layout, backup+old-layout) also pass.
- **2.6.1** | 2026-12-19 — Merging now checks the storage-layout generation of both archives: an archive in the older layout (saved under 52.x) gets a clear message guiding you to open it once in the installed Whiteboard and create / edit a whiteboard (auto-upgrade), instead of producing a library the app cannot open. Added a 7th big button on the Overview tab, "⑦ Merge Two Archives": your current Whiteboard data is used as the base automatically, you only pick the other archive (zip or folder), and after merging a single prompt offers to write the result to Whiteboard right away. The "tested offline" wording was corrected (it works both online and offline).
- **2.6.0** | 2026-12-19 — Added "Merge Archives": combine two independent local libraries into one; the merged gallery lists every whiteboard from both sides and each opens with its own ink / text content (verified in the official app). New "Merge Archives" tab (English / 简体中文), a 14th built-in guide scenario, and the `merge` command (inputs: backup archive / zip / migration pack / store folder; `--apply --yes` writes to this PC with an automatic backup). Outdated "merging is not supported" texts on the Overview page and in the docs were updated.
- **2.5.2** | 2026-12-19 — Auto-backup schedule is now in days, weeks or months: hourly mode is removed; choose every N days, every N weeks on a weekday, or every N months on day 1–28, each with a run time. Existing hourly settings are migrated to daily on load.
- **2.5.1** | 2026-12-19 — Documentation and wording cleanup: the English and Chinese READMEs, the usage guide and in-app messages are now written for users; the English README gained navigation, a table of contents and links, and uses English UI screenshots.
- **2.5.0** | 2026-12-19 — Added progress display: Save / Restore Archive, export / import migration pack, Restore History, Create Restore Point, Compatibility Check, pack / unpack, whiteboard rendering and exports now show the current stage, file index and percentage at the bottom. Added scheduled auto backup and retention: in "Auto Backup Settings…" choose daily at a set time or every 1–23 hours; Windows Task Scheduler runs a full backup in the background and keeps only the latest N archives (default 10, 0 = unlimited; the archive just created is kept). The Guide gained an "Auto Backup & Retention" scenario (13 in total).
- **2.4.0** | 2026-12-19 — Added the in-app "Guide" tab with step-by-step instructions for 13 scenarios, state-based diagnosis and one-click next steps; the Overview status area also suggests the next step; the interface switches between English and 简体中文 live and remembers the choice (auto-selected from the system language on first launch); command-line output follows the UI language; added the English README and the bilingual usage guide.
- **2.3.6** | 2026-12-19 — Safer verification and rendering: archives with a missing or unreadable index file are rejected before import; reading zip archives and migration packs rejects entries with absolute paths or `../`; when one package on the target PC has no data folder yet, the current store name of the other package is used; only table files still active in the manifest are read; a restore point that fails midway is cleaned up; SVG rendering writes to a temp file first and never reuses a stale image.
- **2.3.5** | 2026-12-19 — More accurate store detection: when a standard store and other copies exist in the same `LocalState`, only the standard store is used; restore verifies every file first and aborts on missing, extra or mismatching files before changing data; old archives with several same-package folders only restore the one matching the current store name, otherwise abort; failed backups or packing no longer leave partial output.
- **2.3.4** | 2026-12-18 — More reliable restore: an archive missing its store folder aborts instead of clearing existing data; any locked store (main or Optimized) blocks the whole write; failed manual restore points or auto backups clean up partial files; "Open folder" after a backup points to the archive itself.
- **2.3.3** | 2026-12-14 — UI and documentation unified as user-facing product text; feature names standardized to "Save Archive / Restore Archive / Export Migration Pack / Import Migration Pack / Restore History / Create Restore Point".
- **2.3.2** | 2026-12-14 — Documented the `.zclboard` format: it belongs to another whiteboard app and is not read, backed up or converted by this tool.
- **2.3.1** | 2026-12-14 — Compatibility verified: Whiteboard `52.10201.5809.0` shares the storage layout of `20.11214.5532.0` and migrates / restores across versions; in-app help rewritten in user-facing wording.
- **2.3.0** | 2026-12-14 — Removed the "merge archives" feature: local data has no whiteboard list, so merged objects would not appear as separate whiteboards. The Overview tab keeps six operations.
- **2.2.1** | 2026-12-14 — Corrected the wording of the merge feature.
- **2.2.0** | 2026-12-14 — Added "Restore History" and "Create Restore Point", a one-time first-launch notice, and an automatic backup with file-count check before every write.
- **2.1.0** | 2026-12-13 — Import accepts an archive folder directly; the restore list shows complete archive records.
- **2.0.0** | 2026-12-13 — First release: Save Archive, Restore Archive, Export / Import Migration Pack; restore follows the app's current store name automatically.

[Back to top](#mswb-archive-tool)
