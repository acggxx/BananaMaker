# BananaMaker · One-click flasher

**English** | [中文](README.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/acggxx/BananaMaker)](https://github.com/acggxx/BananaMaker/releases)

> Download: get the latest `BananaMaker.exe` from [Releases](https://github.com/acggxx/BananaMaker/releases) (single Windows x64 executable; run it as Administrator).

BananaMaker is a stripped-down **one-click flashing** tool derived from BananaClone. It does one thing: write a flash package to a TF card.
The interface is a single page: choose a package → choose a target card → click **One-click flash**. The UI supports **Chinese and English**: it follows your browser language by default and can be switched at any time with the **English / 中文** button at the top right (the choice is remembered). Confirmation dialogs, progress logs and error messages follow the selected language.

## What's New in v1.1.1

- **Bilingual interface (Chinese / English)**: automatically follows the browser language; the top-right button switches instantly and remembers the choice via `localStorage`.
- **Translated runtime messages**: confirmation dialog, package information, phases, progress logs and errors are translated on the server via the `X-Banana-Lang` header, so long-running flash jobs also display in the selected language.
- README.en.md added; version bumped to 1.1.1.

## What's New in v1.1.0

- Added `.img`, `.img.gz`, `.bnimg.gz` and `.gz` packages (inner format detected by magic bytes after decompression).
- Raw `.img` flashing: writes the system area, verifies the boot area byte-for-byte, rebuilds the GPT so `banana-data` fills the remaining card capacity, and formats it as exFAT.
- Removed the built-in official MD5 whitelist; the package MD5 is still shown and re-checked before writing.

## Supported package formats

| Format | Description |
| --- | --- |
| `.bnimg` | BananaMaker / BananaClone package (compact / full / legacy system package) |
| `.img` | Raw BananaOS system-area image (GPT + boot + banana-root-a/b), e.g. `banana-rgds-plus.img` from a community build |
| `.img.gz` | gzip-compressed `.img`, e.g. `banana-rgds-plus.img.gz` |
| `.bnimg.gz` / `.gz` | gzip-compressed `.bnimg` or `.img` (the inner format is detected from the decompressed magic bytes, not the extension) |

## How to use

1. Double-click `BananaMaker.exe` (it has an administrator manifest; just accept the UAC prompt). The local UI opens in your browser.
2. Choose a package (`.bnimg` / `.img` / `.img.gz` / `.gz`):
   - `.bnimg` shows package type, source model/capacity, size and creation time;
   - `.img` / `.img.gz` shows image size (compressed size too for gzip), data-area start LBA and the partition list.
3. Select the TF card to flash (only removable disks are listed; system disks never appear).
4. Click **One-click flash**:
   - the app computes the full-file MD5 first (for `.gz`, the MD5 of the original archive, matching `certutil -hashfile "pkg.img.gz" MD5`) and opens a confirmation dialog with the MD5, target card details and an erase warning. Click **Start flashing** only after checking the MD5;
   - there is no built-in official MD5 whitelist: any valid package can be selected and flashed.
5. Flashing:
   - **`.bnimg`**: verify payload/archive SHA-256 → clean target card → write the system area → read back the first 16 MB and compare byte-for-byte → adapt the GPT so the data partition fills the remaining space → format as exFAT → restore data partition contents (compact packages skip game files in `roms` but keep empty directories).
   - **`.img` (raw system image)**: verify GPT / bootloader (`RKNS` idbloader + u-boot FIT) → clean target card → write the system area (source GPT masked so Windows cannot mount it mid-write) → clear the backup GPT that falls inside the data area → read back and verify the first 16 MB byte-for-byte → rebuild the GPT with a new `banana-data` partition filling the remaining space → refresh the partition table → format `banana-data` as empty exFAT (label `BANANA`) → done.
   - **`.gz`**: stream-decompress into a temporary file (in the archive's folder when possible; removed on success, failure or cancel), then follow the `.bnimg` or `.img` path according to the inner format. The decompression percentage is shown in the progress bar.
6. When it finishes, a dialog says the flash is complete and shows the package MD5 again. The TF card can be put back into the handheld.

## Tamper / mis-flash protection

| Mechanism | Description |
| --- | --- |
| Package MD5 shown | The confirmation dialog shows the full-file MD5; compare it with the value published by the distributor. No official whitelist is built in |
| MD5 recheck | The MD5 is recomputed immediately before writing; if it differs from the confirmed value, the flash is aborted (protects against the file being swapped after confirmation) |
| Package integrity | `.bnimg` streams SHA-256 checks of payload/archive; `.img` checks GPT CRCs and bootloader signatures; `.gz` relies on gzip's CRC32 and length checks |
| Boot-area read-back | The first 16 MB (idbloader + u-boot FIT) is read back and compared byte-for-byte; for raw images the primary GPT area / disk signature are excluded because the GPT is rebuilt afterwards |
| Target card checks | Only USB/SD removable cards are allowed; `.img` also requires the card's real capacity ≥ the system payload (read from the device, protects against fake-capacity cards) |

> Distribution tip: ship **the package plus its MD5**. The user checks the MD5 in the confirmation dialog against the value published by the distributor (QQ group 1060476947). The tool does not restrict package sources, but still validates the image/package format and integrity.

## Current release (v1.1.1 build)

- Bilingual Chinese / English UI, including dialogs, progress logs and errors
- Supports `.bnimg`, `.img`, `.img.gz`, `.bnimg.gz` and `.gz` packages
- Raw `.img` flashing with boot-area verification and an `banana-data` partition that fills the card
- No built-in official MD5 whitelist; MD5 is displayed and re-checked before writing
- QQ group: 1060476947

## Example release note for users

```
【BananaMaker one-click flasher v1.1.1】
Package: banana-rgds-plus.img.gz (151.3 MB, 592.0 MB uncompressed)
Package MD5: xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
How to use: unzip → right-click BananaMaker.exe and run as Administrator → choose the package
(.bnimg / .img / .img.gz all supported) → choose the TF card → click "One-click flash" →
check that the MD5 in the dialog matches the one above → click "Start flashing" → wait.
```

## Changing the flash package

No source changes and no rebuild are needed: the MD5 whitelist was removed, so just pick a new `.bnimg` / `.img` / `.img.gz` in the UI. If you publish an MD5 for users to check, compute it with `certutil -hashfile "pkg.img.gz" MD5` and ship it alongside the package.

## Project layout

```
BananaMaker/
├─ bananamaker.py       main program (backend + embedded frontend, single file)
├─ build.bat            PyInstaller script (--onefile --windowed --uac-admin)
├─ LICENSE              MIT
├─ assets/icon.ico      app icon (generated by tools/make_icon.py)
├─ tests/test_core.py   unit tests: GPT adapt/rebuild, bnimg headers, raw img checks,
│                       gzip detection/decompression, archive I/O, MD5 display/recheck, i18n
└─ tools/make_icon.py   icon generator
```

## Technical notes

- Local API (listens on `127.0.0.1:47621` only):
  - `GET /api/ping`, `GET /api/disks`, `GET /api/job`
  - `GET /api/image_info?path=` (reads `.bnimg` header / `.img` GPT and bootloader markers / `.gz` inner header; only the gzip head is decompressed for detection)
  - `GET /api/md5?path=` (full-file MD5; returns `md5` / `size` / `elapsed`, no whitelist)
  - `POST /api/start {path,dst,md5}` (recomputes MD5, compares with the confirmed value, starts the flashing thread by format/gzip)
  - `POST /api/job/cancel`, `POST /api/browse`, `POST /api/exit`, `POST /api/elevate`
  - all JSON endpoints accept the `X-Banana-Lang: en` header to return English messages; the default is Chinese
- `.img` checks: the GPT must contain `boot` and at least one `banana-root*` partition, `RKNS` at sector 64 and `d00dfeed` (u-boot FIT) at sector 16384; the data-area start is the existing `banana-data` or the end of the largest partition + 1; the image must be long enough to cover the data-area start.
- `.img` target checks: free space must hold the system area + 1 MB of data partition; the real device capacity is read via `IOCTL_DISK_GET_LENGTH_INFO` and must be ≥ the system payload.
- `.gz` decompression: streamed to a temporary file (same folder as the archive if possible, otherwise the system temp folder), original archive MD5 checked before writing, inner magic bytes decide the `.bnimg` / `.img` path; temporary files are removed on completion, failure or cancel.
- Computed MD5 matches Windows `certutil -hashfile "file" MD5` (case-insensitive).
- Reliability inherited from BananaClone: offline disks are brought online, transient reader failures reopen the disk and retry, write errors include offset and WinError details; raw image writes mask the source GPT so Windows cannot mount a volume mid-write.
- Only USB/SD/MMC removable disks are listed; system/boot disks never appear as targets.

## Tests

```bat
python -m unittest discover -s tests -v
```
