# MSWB Archive Tool · Usage Guide

Step-by-step guide for backing up, restoring and migrating Microsoft Whiteboard (Windows desktop) local data.

Applies to: v2.5.2 | [简体中文](USAGE.md) | [Back to README](../README.en.md) | Downloads: [Releases](https://github.com/Tim-Zhan/ms-whiteboard-archive-tool/releases)

> This guide mirrors the in-app "Guide" tab. Switch 简体中文 / English at the top right of the app window.

---

## Contents

1. [Quick Start](#1-quick-start)
2. [Save Archive (Routine Backup)](#2-save-archive-routine-backup)
3. [Restore an Archive](#3-restore-an-archive)
4. [Restore History (Roll Back)](#4-restore-history-roll-back)
5. [Create a Restore Point](#5-create-a-restore-point)
6. [Auto Backup & Retention](#6-auto-backup--retention)
7. [Export Migration Pack (Source PC)](#7-export-migration-pack-source-pc)
8. [Import Migration Pack (Target PC)](#8-import-migration-pack-target-pc)
9. [Reinstall / Uninstall / New PC](#9-reinstall--uninstall--new-pc)
10. [App Upgrade & Downgrade](#10-app-upgrade--downgrade)
11. [Status & Troubleshooting](#11-status--troubleshooting)
12. [FAQ](#12-faq)
13. [Scope, Limits & Safety](#13-scope-limits--safety)
14. [Merge Two Archives](#14-merge-two-archives)

---

## 1. Quick Start

### In one minute
· The tool does four things: save an archive (backup), restore an archive, export/import a migration pack, and restore a previous version.
· Every write operation first backs up the current data automatically and verifies each file with SHA-256.
· It only works on Microsoft Whiteboard's local data on this PC. Cloud content is never touched and the tool never goes online.

### Recommended flow
1. Start Microsoft Whiteboard once so it creates or opens its data, then exit it completely (right-click the tray icon → Exit).
2. Open the Overview tab of this tool and confirm the status shows "Local data: N store(s)".
3. Click "① Save Archive" and wait for "Archive verification passed". Keep this archive as your safety net.
4. Moving to a new PC: "③ Export Migration Pack" on the source PC → "④ Import Migration Pack" on the target PC.
5. If a result is not what you expected: click "⑤ Restore History" and pick a point in time from before the operation.

### Before writing
⚠ Before restore, import and history restore, the tool asks you to close Microsoft Whiteboard. Unsaved whiteboard content will be lost.
· Archives are stored in "Documents\MSWB-存档" by default. Copy them to another drive or cloud storage regularly.
· Each automatic pre-write backup uses disk space comparable to your data. Delete old backups yourself once you have confirmed the result.

### Every scenario
Pick one in "Scenario Guides" on the left: routine backup, restore, restore history, create restore point, export migration pack, import migration pack (new PC), reinstall/new PC, upgrade/downgrade, troubleshooting, FAQ, scope and limits.

---

## 2. Save Archive (Routine Backup)

### When to use
· On first use, or when you have not backed up for a long time.
· Before installing, uninstalling or reinstalling Microsoft Whiteboard.
· Before upgrading or downgrading the app.
· Before upgrading Windows, replacing a drive or reinstalling the system.
· Before moving data to another PC.

### Steps
1. On the Overview tab, click "① Save Archive".
2. Wait for it to finish. The tool copies every Whiteboard local store (main and Optimized packages) and any .whiteboard files found on disk into the archive folder, and writes manifests (manifest.json, index.json) plus a zip copy.
3. When "Archive Created" appears, confirm the verification shows "OK N, mismatch 0, missing 0" and choose whether to open the archive folder.
4. Optional: copy the archive folder or zip to a USB drive, external disk or cloud storage as an independent copy.

### Reading the result
· Archive location: Documents\MSWB-存档\MSWB-Backup-YYYYMMDD-HHMMSS\ (the same-named .zip is the compressed copy).
· The archive records size, modified time and SHA-256 for every file. Verify it later on the Advanced · Backup & Restore tab, or with the CLI: mswb.py verify.
· Mismatch or missing files mean the archive was not written completely (disk full, security software blocking, or an unreadable source file). Do not use that archive: free some disk space, run "Save Archive" again; if it still fails, report the message on the project's Issues page.

### Notes
· Saving only reads data and never modifies anything, so it also works while the app is running; for a consistent snapshot, exiting the app first is still recommended.
· By default archives live in "Documents\MSWB-存档", on the same drive as the Whiteboard data. If that drive fails, both are lost — keep a copy elsewhere.

---

## 3. Restore an Archive

### When to use
· You deleted or changed whiteboard content by mistake and need an earlier state.
· After a reinstall, a failed upgrade or data corruption, when a known-good archive exists.
· You received an archive created by this tool and want to write it back to this PC.

### Before you start
· The archive must be complete: on the Advanced · Backup & Restore tab, select it and click "Verify" — the result should be "mismatch 0, missing 0". Restore also verifies automatically and refuses damaged archives.
⚠ Exit Microsoft Whiteboard completely (tray icon → Exit). If the app is running, the tool asks whether to close it now; unsaved content will be lost.

### Steps
1. On the Overview tab, click "② Restore Archive" and pick an archive from the list (newest first, latest selected by default). With only one archive it goes straight to confirmation.
   Alternatively, enter or browse an archive folder / zip in the "Restore / Verify" area of the Advanced · Backup & Restore tab, then click "Restore".
2. The confirmation dialog shows the archive path; click Yes to continue.
3. Wait for completion. The tool will:
   · save the current local data as <store>.pre-restore-<timestamp> (automatic backup);
   · replace the local stores with the archive (the store folder name follows the one the app currently uses on this PC);
   · verify every file against the manifest by SHA-256.
4. Click OK, then start Microsoft Whiteboard to check the result.

### Reading the result
· "verified N match / 0 mismatch": the write succeeded. If the app still shows old content, exit it completely and start it again.
· Any "mismatch": disk files were changed by another program (often antivirus or sync software). The archive itself is fine — retry with sync/protection paused, or roll back with "⑤ Restore History".
· The app is empty or misses content after restore: the app did not adopt the written cache (usually a version difference or cloud overwrite). The data was written; roll back anytime with "⑤ Restore History".

---

## 4. Restore History (Roll Back)

### When to use
· You just restored or imported, but the result is not what you expected.
· You want to return to the state before a write operation.

### Where previous versions come from
· Before every write (② Restore, ④ Import, and ⑤ Restore History itself), the tool copies the current data to <store>.pre-restore-<timestamp>.
· Manual restore points (⑥) are saved as <store>.rollback-<timestamp>; they also appear in the list, marked "manual restore point".
· The list is sorted newest first. Backups made for the main and Optimized packages in one operation are merged into one entry.

### Steps
1. Click "⑤ Restore History" and choose a point in time.
2. The confirmation shows the target time; click Yes. The tool closes the app, saves the current data as another backup, then writes the archive back and verifies every file.
3. Start the app to confirm. If still not satisfied, open "⑤" again and pick an earlier time.

### Notes
· Restore History only changes the app's local data; archives in "Documents\MSWB-存档" are never deleted.
· Automatic backups and restore points take as much disk space as your data. When no longer needed, delete old .pre-restore-* / .rollback-* folders in the corresponding LocalState folder to free space.

---

## 5. Create a Restore Point

### When to use
· Before an uncertain operation (trying a new app version, manual edits, cleaning data), keep a known state to return to.
· To mark the current "working" state explicitly.

### Steps
1. Exit Microsoft Whiteboard first (recommended).
2. Click "⑥ Create Restore Point". If the app is running, the tool warns that data may still be written and the restore point could be incomplete; close the app first if possible.
3. When done, it reports the number of stores, files and the time. Restore points live in each package's LocalState folder as <store>.rollback-<timestamp>.
4. To restore, open "⑤ Restore History" and pick the entry marked "(manual restore point)".

### Notes
· Restore points stay on this PC and are not copied into "Documents\MSWB-存档" automatically. For long-term retention, also run "① Save Archive".
· Creating a restore point never modifies current data.

---

## 6. Auto Backup & Retention

### When to use
· You want Whiteboard data archived automatically on a schedule without clicking "① Save Archive" each time.
· The archive folder has accumulated too many old archives and you only want to keep the latest few.

### Enable and configure
1. On the Overview tab click "Auto Backup Settings…" (or pick this scenario in the Guide tab and click the button at the bottom).
2. Tick "Enable scheduled auto backup (Windows Task Scheduler)".
3. Choose the interval (days, weeks or months) and the run time (HH:MM, 24-hour clock):
   · Daily: every N days, N from 1 to 365 (1 = every day), e.g. every 1 day at 12:00;
   · Weekly: every N weeks on a weekday, N from 1 to 52, e.g. every 1 week on Monday at 09:00;
   · Monthly: every N months on a day of month, N from 1 to 12 and day 1–28 (so it exists in every month), e.g. every 1 month on day 1 at 12:00.
4. Set "Max archives to keep": default 10; 0 means unlimited.
5. Click "Save & Apply". The tool registers a Windows scheduled task named MSWB-ArchiveTool-AutoBackup; the status shows "Registered" once active.

### How it runs and what is kept
· On schedule, Windows Task Scheduler invokes this program in the background to run a full backup (same content as "① Save Archive": complete stores + manifest + zip).
· Scheduled backups run even when this window is closed; nothing is shown on screen when running in the background.
· Retention applies to every backup (manual and scheduled): after a successful backup only the latest N archives are kept; older archive folders and matching zips are deleted together.
· The archive just created is never removed; setting 0 deletes nothing.
· Auto backups still live in "Documents\MSWB-存档", on the same drive as your data — copy important archives to a USB drive or cloud storage as well.

### Notes
· Turning off "Enable scheduled auto backup" and saving removes the scheduled task but keeps existing archives.
· Manual "① Save Archive" is also subject to the retention limit; set it to 0 or a larger number if you want to keep older archives.
· If you move the program folder, open the settings and click "Save & Apply" again so the scheduled task points to the new path.
· The same can be done from the command line: py mswb.py autobackup (uses the settings to back up once and prune), or py mswb.py backup --keep 5.

---

## 7. Export Migration Pack (Source PC)

### When to use
· You are about to move Whiteboard data to another PC.
· You need to carry an archive to a machine without network access.

### Steps
· Shortcut: on the Overview tab click "③ Export Migration Pack". The tool takes the latest archive in "Documents\MSWB-存档" and packs it to Desktop\白板存档-YYYYMMDD-HHMM.mswbpack.
· Choose an archive yourself: on the Advanced · Migration Pack tab, section "① Pack (source device)", select any archive folder or zip (or click "Use backup selected above" to bring in the path from Advanced · Backup & Restore), then click "Pack as .mswbpack…" and choose where to save.

### Notes
· A .mswbpack is a zip file containing the archive's index.json, manifest.json and all files, with SHA-256 kept per file.
· Make sure the data is current: if recent edits have not been archived yet, run "① Save Archive" before exporting.
· Copy the .mswbpack to the target PC via USB drive, external disk or network, then run "④ Import Migration Pack" there.

---

## 8. Import Migration Pack (Target PC)

### When to use
· You bought a new PC and want to bring the old whiteboard data over.
· You reinstalled Windows or the app and need to recover the data.

### Prepare the target PC
1. Install the same (or a newer) version of Microsoft Whiteboard as on the source PC.
2. Start the app once so it creates its local data folder, then exit completely (tray icon → Exit, or confirm in Task Manager that no WhiteboardWRT.exe process remains).

### Steps
1. On the Overview tab, click "④ Import Migration Pack".
2. In the prompt choose:
   · Yes: pick a migration file (.mswbpack or .zip);
   · No: pick an unpacked archive folder (must contain index.json);
   · Cancel: stop.
   Alternatively, unpack and verify first in section "② Unpack (target device)" of the Advanced · Migration Pack tab, then click "Restore" on that folder in Advanced · Backup & Restore.
3. The tool verifies the pack (SHA-256 per file). If verification fails it stops without touching local data.
4. After confirmation it closes the app, backs up current data, writes the archive and verifies every file.
5. Start Microsoft Whiteboard to check the result.

### Normal log lines
· "App currently uses XXX (archive has YYY), writing with the current name": the target's store folder name differs from the source; the tool follows the target's current name automatically.
· "Verified: N/N files identical to the archive": the write is complete.

### Notes
⚠ The target PC must have the app installed and started once; otherwise there is no data folder to write into.
· Only local cache data is migrated; cloud content is not involved. If both installs use the same Microsoft account, the app may sync with the cloud after going online — trust what the app actually shows.
· Cross-version migration has been tested with 20.11214.5532.0 and 52.10201.5809.0.

---

## 9. Reinstall / Uninstall / New PC

### Before uninstalling or reinstalling Microsoft Whiteboard
1. Exit the app completely.
2. On the Overview tab run "① Save Archive" and confirm verification passes.
3. Also copy the archive folder (Documents\MSWB-存档) or the exported .mswbpack to a USB drive / cloud storage.

### After uninstalling or reinstalling
1. Start the app once, then exit it completely so it creates its local data folder again.
2. To bring old data back: click "② Restore Archive" and pick the archive, or click "④ Import Migration Pack".
3. Start the app to confirm.

### New PC
1. Old PC: exit the app → "① Save Archive" → "③ Export Migration Pack"; copy the .mswbpack to the new PC.
2. New PC: install the app, start it once and exit → "④ Import Migration Pack" → start the app to confirm.
3. Once confirmed, keep the archive on the old PC for a while until the new PC has been stable.

### System reinstall / drive format
⚠ Archives are stored in "Documents\MSWB-存档" by default. If the system drive will be formatted, copy the archive to another partition or external storage first.
· Restore points and automatic backups live in the app data folder (LocalState) and are lost with a system reinstall. For long-term retention, rely on "Save Archive".

---

## 10. App Upgrade & Downgrade

### Before upgrading Microsoft Whiteboard
1. Exit the app and run "① Save Archive".
2. If you are happy with the current state, also click "⑥ Create Restore Point" for a local fallback.

### After upgrading
1. Start the app once so it migrates data in its own way, then exit.
2. Back in this tool, run "Compatibility Check" (button on the Overview tab): make sure app version, store folders, key count, comparator and log status look normal.
3. If content looks wrong after the upgrade: run "② Restore Archive" and pick the pre-upgrade archive. The new app may already have changed the storage format; if restoring the old archive does not help, use "⑤ Restore History" to return to the post-upgrade state and report to Microsoft.

### Downgrading to an older version
⚠ Downgrading is the riskiest case: stores written by the new version may not be recognized by the old one.
· Always run "① Save Archive" before downgrading. To get data back afterwards, use the archive with "② Restore Archive"; do not rely on the old version reading the new store on its own.

### Compatibility
· Verified versions: 20.11214.5532.0 and 52.10201.5809.0.
· As long as the storage layout is unchanged (SURFACE-*.50 under LocalState is still a LevelDB store), backup, restore and migration keep working.
· If "Compatibility Check" reports a read failure or an unknown comparator, backup and full-store restore usually still work; key-value analysis features may be affected.

---

## 11. Status & Troubleshooting

### 1. Reading the status area
· Local data: number and total size of local stores found. If it says "No local Whiteboard data found", start the app once and click Refresh.
· Latest archive / N total: the most recent successful archive with time, file count and size.
· Restorable versions: how many points in time are available for "⑤ Restore History".
· App status: whether Microsoft Whiteboard is running; write operations require it to be closed.

### 2. Verification results
· OK N, mismatch 0, missing 0: the archive is complete and safe to restore.
· Mismatch X: file content differs from the SHA-256 in the manifest — the archive is damaged or modified. Do not use it; save a new archive.
· Missing X: files listed in the manifest are absent from the archive folder, usually an incomplete copy. Save or export again.

### 3. Common messages and what to do
· "Microsoft Whiteboard is running": exit the app before write operations. Choose Yes in the prompt to let the tool close it, or exit manually and retry; unsaved content will be lost.
· "Archive verification failed … Aborted": restore/import did not change local data. Use another intact archive, or run "① Save Archive" again.
· "verified X match / Y mismatch": disk files differ from the archive after writing — often antivirus or sync software modified them. Retry, or roll back with "⑤ Restore History".
· Restore succeeded but the app still shows old content: exit the app completely (tray icon → Exit) and start it again; also make sure no other Whiteboard version is running.
· The app is blank or misses content: the app did not adopt the written cache (version difference or cloud overwrite). Roll back with "⑤ Restore History".
· "No local Whiteboard data found": the app has never started, was uninstalled, or its data folder was cleaned. Start it once and refresh.
· "Cannot close the app": end WhiteboardWRT.exe in Task Manager and retry.
· "④ Import Migration Pack" says the pack is incomplete: it was damaged in transit. Export and transfer again; do not use the failed unpacked content.
· Restore points / auto backups take noticeable space: look under %LOCALAPPDATA%\Packages\Microsoft.Whiteboard*\LocalState for <store>.pre-restore-* and <store>.rollback-* folders; delete old ones manually once you are sure you do not need them.

---

## 12. FAQ

### Why can't I export just one whiteboard?
Microsoft Whiteboard keeps everything in one LevelDB store: each whiteboard's objects cross-reference library-level structures and indices, and the app offers no single-whiteboard export/import entry. This tool therefore backs up and migrates complete stores; to combine the whiteboards of two archives into one, use [14. Merge Two Archives](#14-merge-two-archives). See "About".

### Can two archives be merged into more whiteboards?
Yes (since 2.6.0). Open the "Merge Archives" tab, pick the two archives (folder, zip, migration pack or store folder) and click "Start Merge": the merged gallery lists all whiteboards from both sides and each opens with its own content. Both archives must come from the same Whiteboard version (20.11214.x); if both sides edited the same base whiteboard differently, Archive A (base) wins. See [14. Merge Two Archives](#14-merge-two-archives).

### Will restoring overwrite my current data?
It replaces the whole store, but first saves the current data as <store>.pre-restore-<timestamp>, which you can recover in "⑤ Restore History".

### Can archives be used on another PC? The store folder name is different.
Yes. Restore/import follows the store folder name the target PC currently uses; no manual renaming is needed.

### Can .whiteboard files be imported into the app?
No. The desktop app does not read .whiteboard files; that format belongs to the web version. "Advanced · Whiteboard Files" only analyzes, identifies and exports them; nothing is written to the app.

### Can SVG become editable ink?
No. On the Advanced · Whiteboard Files tab, an SVG with geometry can be rendered to a high-resolution PNG, then inserted in the app as a picture.

### Where are auto backups and restore points stored? How much space do they use?
In the app data folder LocalState, next to the current store, with a .pre-restore- or .rollback- suffix. Their size is comparable to your data (tens to a few hundred MB). Delete old ones manually when no longer needed.

### Does the tool go online or upload my data?
No. It never connects to the network, has no telemetry, and only reads/writes local files.

### What is .zclboard? Why isn't it backed up?
It belongs to a different whiteboard app and is unrelated to Microsoft Whiteboard. Scanning only counts how many files were skipped.

### How do I use the command line?
Every GUI feature is also available from the command line, which is handy for batch or scheduled use, for example:
$ py mswb.py backup
$ py mswb.py verify "D:\archive-folder"
$ py mswb.py pack "D:\archive-folder" -o D:\wb.mswbpack
See the "Command-line reference" in the README, or run py mswb.py --help.

---

## 13. Scope, Limits & Safety

### What the tool does
· Full-store backup (①), full-store restore (②), migration pack export/import (③④), automatic pre-write backups with history restore (⑤), manual restore points (⑥), merging two archives ("Merge Archives" tab / CLI merge).
· Backs up automatically before every write and checks file counts; verifies every file against the manifest before restoring; verifies every file again after writing.
· Works only on Microsoft Whiteboard's local data folders on this PC; cloud content is never modified.

### What the tool does not do
· Export/import a single whiteboard (the app has no such interface).
· Merge per-object edits made to the same base whiteboard in both archives (Archive A wins).
· Write .whiteboard files into the app, or turn SVG into editable ink.
· Read, back up or convert .zclboard files.
· Go online, upload or collect data.

### Safety advice
· Before important operations, run "① Save Archive" and copy the archive to another drive or cloud storage.
· Exit Microsoft Whiteboard completely before write operations.
· Read the disclaimer and "About" on first use.
· Run "Compatibility Check" regularly, especially after app upgrades.
⚠ Automatic backups and restore points live on the same drive as the original data; they cannot replace off-site or offline archives.

### Disclaimer (summary)
· Third-party open-source software, not affiliated with, authorized by or endorsed by Microsoft Corporation; Microsoft Whiteboard is its trademark.
· The tool reads and writes the app's local database directly, which carries inherent risk; the author accepts no liability for data loss or corruption.
· Provided "AS IS", without warranty of any kind. See the first-run disclaimer and the README for the full text.

---

## 14. Merge Two Archives

### When to use
· You used Microsoft Whiteboard on two PCs and want all whiteboards from both on one PC (not a whole-store replace).
· You have an older archive and want to add its whiteboards to the current library while keeping the existing ones.

### The easy way (recommended)
1. On the Overview tab click **⑦ Merge Two Archives**.
2. When asked, pick the other archive: Yes = an archive zip (zip / .mswbpack), No = an archive folder (backup archive folder or store folder), Cancel = exit. Your current Whiteboard data is used as the base automatically.
3. Confirm and wait. A dialog shows the gallery card count and asks whether to write the result to Whiteboard now: Yes = closes Whiteboard → backs up the current library → writes the merged library; No = keeps the merged library only (write it later from the Merge Archives tab).
4. Reopen Microsoft Whiteboard; the gallery lists all whiteboards from both sides.

> To pick both archives yourself (for example merging two old archives, or only generating a new library), use the "Merge Archives" tab below or the command line.

### Requirements
· Both archives must use the same layout generation (current 20.11214.x). An archive in the older layout (saved under 52.x) is detected and rejected without damaging anything; to upgrade it, open that library once in the installed Microsoft Whiteboard and create or edit a whiteboard (the app upgrades it automatically), then save a fresh archive and merge.
· If both sides edited the same base whiteboard differently, Archive A (base) wins.

### Steps (Merge Archives tab)
1. Open the "Merge Archives" tab.
2. Pick "Archive A (base)" and "Archive B (to merge in)": a backup archive folder or `.zip` created by this tool ("Folder…" / "Zip/Pack…"), a migration pack `.mswbpack` ("Zip/Pack…"), or a `SURFACE-159.50` store folder under `LocalState` ("Folder…").
3. "Output to" can stay empty (default `Documents\MSWB-存档\MSWB-Merged-<time>`) or point to an empty folder.
4. Click "Start Merge" and wait. The log first states whether the two archives are "same-origin" (same PC / same base library: in-place revival merge, no ID remapping, bucket chains spliced) or "different-origin" (different PCs / installations: remap-and-isolate merge), then lists: both archive locations, how many deleted-card skeleton objects were revived or how many objects were remapped, the bucket-chain splice result (same-origin), B's and the merged row chain (that is the gallery card count) and record chain, the **reference-count recalibration** ("引用计数校正: N GUID reference-count objects rewritten from actual references after the merge", since v2.6.5), and the read-back verification. One board (same metadata GUID) is kept only once; the log notes that the base version is kept and no duplicate card is linked.
5. When "Merge complete" appears, the output folder holds a complete new local library; neither input archive was modified.
6. Make sure Microsoft Whiteboard is closed, click "Write to Whiteboard…" and confirm. The current library is saved as `<store>.pre-restore-<timestamp>` first, then replaced by the merged library.
7. Open Microsoft Whiteboard: the gallery lists all whiteboards from both sides, and each opens with its own content.

### Reading the result
· "Merged row chain … (N cards)" — N is the gallery card count after merging (including the shared base whiteboard).
· **Same-origin archives** (since v2.6.4): the log shows "same-origin … in-place revival merge (no ID remapping, bucket chains spliced)". The base is kept as is; objects unique to B plus missing edges and indices are added unchanged (no remapping). Boards deleted from the base but still alive in B are revived ("revived whiteboard skeleton objects …") and re-linked to the gallery; shared storage-engine bucket chains are spliced into one complete chain ("bucket-chain splice: …") so that every card in the merged library deletes cleanly without crashing. "Remapped objects" is 0 in this mode.
· **Different-origin archives**: "Remapped objects" are objects that shared an ID but differed in content (random GUIDs, chain pointers, timestamps, ...); they were moved to a fresh ID range with every pointer rewritten. Among them, low-ID objects in B's card dependency closure that collide with A (e.g. a B row node sharing an ID with an A record-page node) are forcibly isolated and reported separately as low-ID collisions.
· Same-origin merging splices the shared bucket chains (the storage engine's index entry chains) of both sides end to end; B's 26-byte store-level edges are added only for keys the base does not have, and same-key conflicts keep the base version.
· Each whiteboard keeps its own "last edited" time; the base card comes from Archive A.
· **Reference-count recalibration** (since v2.6.5): a log line "引用计数校正：N 个 GUID 引用计数对象按融合后实际引用数重写" means the GUID reference counts shared across boards were recomputed from the actual references in the whole merged store; this is the key step that fixes "deleting the last remaining card crashes". If the line is missing, an older build was used — merge again with the new version.
· The merged library can open and delete every card; deleting down to the last card (even to zero) never crashes. After deleting a card the library reopens normally, and merging it again with another archive works too (a deleted card that still exists in the other archive comes back). Reopening a 0-card library makes the official app create a blank whiteboard automatically, which is normal behaviour.

### Command line
```bat
py mswb.py merge "D:\ArchiveA" "D:\ArchiveB" -o D:\merged
py mswb.py merge "D:\ArchiveA.zip" "D:\store-folder" --apply --yes
```
· Inputs can be a backup archive folder / zip, a migration pack, or a store folder.
· Without `--apply` only the new library is generated; `--apply --yes` backs up the current library first and then writes the merged one.
· `--to DIR` selects the target packages folder (same as restore); `--force` proceeds even if the store is locked.

### Tips & troubleshooting
· Error "not a store of this Whiteboard version (20.11214.x): missing whiteboard list page objects": the path is not the main app's store (Microsoft.Whiteboard_8wekyb3d8bbwe), possibly an old or modified app folder; pick `LocalState\SURFACE-159.50` instead.
· If the gallery is not what you expected after writing: use "⑤ Restore History" and pick the automatic pre-write point to roll back.
· Merging does not attempt per-object merging when the same base whiteboard was edited in both archives: Archive A wins.
