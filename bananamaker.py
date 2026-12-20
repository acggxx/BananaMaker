#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""BananaMaker - one-click flasher for BananaOS handhelds.

Only one operation: flash a package onto a TF card (image restore).
Supported packages:
  * .bnimg                    BananaMaker / BananaClone package (system / full / compact)
  * .img                      raw BananaOS system-region image (GPT + bootloaders + boot + roots)
  * .img.gz / .bnimg.gz / .gz  gzip-compressed version of the above

Before flashing starts the user checks the package MD5 shown on screen.
Raw images are written to the system region, GPT is rebuilt with a fresh
banana-data partition filling the rest of the card, and it is formatted exFAT.
The package is verified before writing and the boot area is read back
byte-for-byte after writing.

Windows only.  Needs administrator rights for raw disk access.
"""

import base64
import ctypes
import gzip
import re as _re
import hashlib
import json
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import urllib.request
import uuid
import webbrowser
import zlib
from ctypes import wintypes
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

APP_NAME = "BananaMaker"
VERSION = "1.1.1"
DEFAULT_PORT = 47621

SECTOR = 512
CHUNK = 256 * 1024                    # USB card readers reject 1MB single writes
MAGIC = b"BNCLONE1"
HEADER_SIZE = 4096
IMAGE_VERSION = 2
MODE_SYSTEM = 1
MODE_FULL = 2
MODE_COMPACT = 3         # v2 compact: system payload + data archive (no roms files)
DATA_PART_NAME = "banana-data"
DATA_LABEL = "BANANA"

CREATE_NO_WINDOW = 0x08000000

# --------------------------------------------------------------------------
# English localization (UI language selected via X-Banana-Lang header)
# --------------------------------------------------------------------------
_EN_EXACT = {
    "准备中": "Preparing",
    "准备中…": "Preparing…",
    "完成": "Done",
    "全部完成": "All done",
    "已取消": "Cancelled",
    "任务已取消": "Task cancelled",
    "错误": "Error",
    "失败": "Failed",
    "新建": "new",
    "重建": "rebuilt",
    "无": "none",
    "存在": "present",
    "缺失": "missing",
    "引导区": "Boot area",
    "目标卡": "Target card",
    "源设备": "Source device",
    "目标设备": "Target device",
    "精简刷机包": "Compact package",
    "系统刷机包（旧格式）": "System package (legacy format)",
    "完整刷机包": "Full package",
    "系统区镜像（.img.gz）": "System image (.img.gz)",
    "系统区镜像（.img）": "System image (.img)",
    "系统区镜像": "System image",
    "BananaOS 系统镜像": "BananaOS system image",
    "清理目标卡分区表": "Cleaning target partition table",
    "正在写入引导程序与系统区": "Writing bootloader and system area",
    "正在写入系统与引导区": "Writing system and boot area",
    "正在写入刷机包到目标卡": "Writing package to target card",
    "正在写入镜像到目标卡": "Writing image to target card",
    "校验引导程序": "Verifying bootloader",
    "修正分区表（适配目标卡容量）": "Adjusting the partition table to fit the target card",
    "重建分区表（新建/扩展 banana-data）": "Rebuilding the partition table (create/extend banana-data)",
    "刷新分区表": "Refreshing the partition table",
    "格式化数据分区（exFAT）": "Formatting the data partition (exFAT)",
    "清理数据分区起始区": "Cleaning the data partition start area",
    "清理数据区起始扇区": "Cleaning the data-area start sectors",
    "扩展数据分区文件系统": "Extending the data partition filesystem",
    "正在解压刷机包（gzip）": "Decompressing package (gzip)",
    "解压完成": "Decompression complete",
    "内部为 BananaMaker 刷机包": "Inner format: BananaMaker package",
    "内部为系统区镜像 (.img)": "Inner format: raw system image (.img)",
    "读取刷机包文件失败（文件被截断？）": "Failed to read the package file (truncated?)",
    "请先选择刷机包文件": "Select a package file first",
    "请先选择刷机包": "Select a package first",
    "刷机包文件不存在": "Package file does not exist",
    "刷机包文件不完整": "Incomplete package file",
    "刷机包校验通过": "Package verification passed",
    "校验刷机包完整性": "Verifying package integrity",
    "需要管理员权限": "Administrator rights required",
    "需要管理员权限，请点击右上角“以管理员身份重启”":
        "Administrator rights required; click “Restart as Administrator” at the top right",
    "已有刷机任务正在进行，请等待完成或先取消":
        "A flash task is already running; wait for it to finish or cancel it first",
    "不能选择系统盘作为目标卡": "A system disk cannot be used as the target card",
    "不能选择系统盘作为源卡": "A system disk cannot be used as the source card",
    "源卡和目标卡不能是同一张卡": "The source and target cards cannot be the same card",
    "目标卡必须是 USB/SD 读卡器中的外置存储卡（不支持内置磁盘）":
        "The target must be a removable card in a USB/SD reader (internal disks are not supported)",
    "源卡必须是 USB/SD 读卡器中的外置存储卡（不支持内置磁盘）":
        "The source must be a removable card in a USB/SD reader (internal disks are not supported)",
    "未知刷机包模式": "Unknown package mode",
    "未知克隆模式": "Unknown clone mode",
    "没有正在运行的任务": "No running task",
    "无法请求管理员权限": "Unable to request administrator rights",
    "gzip 压缩包内容为空或已损坏": "The gzip archive is empty or corrupt",
    "刷机包中的归档数据不完整": "The archive data in the package is incomplete",
    "正在向数据分区恢复文件（跳过 roms 游戏，保留空目录）":
        "Restoring files to the data partition (skipping roms games, keeping empty folders)",
    "精简刷机包的数据归档已损坏（标识无效）": "The compact package archive is corrupt (invalid marker)",
    "刷机包归档中的路径无效": "Invalid path in the package archive",
    "刷机包归档中的文件名编码无效": "Invalid filename encoding in the package archive",
    "刷机包归档条目类型无效": "Invalid entry type in the package archive",
    "刷机包归档长度与刷机包头不一致": "Archive length does not match the package header",
    "文件内容被截断": "File content was truncated",
    "路径过长：": "Path too long: ",
    "读取镜像文件失败": "Failed to read the image file",
    "无法创建临时解压文件（请检查磁盘空间与写入权限）：":
        "Cannot create a temporary decompression file (check disk space and write permission): ",
    "一键刷机 · ": "One-click flash · ",
    "刷机包 MD5：": "Package MD5: ",
    "错误：": "Error: ",
    "(空)": "(empty)",
    "目标卡实际容量 ": "Target card actual capacity ",
    "未知": "unknown",
    "数据归档 ": "data archive ",
    "该磁盘已联机": "The disk is already online",
    "该磁盘已经联机": "The disk is already online",
    "无法": "cannot",
    "拒绝": "denied",
    "警告：分区表已扩展到整卡，但文件系统扩展未确认成功，可在 Windows 磁盘管理中检查":
        "Warning: the partition table was extended to the whole card, but filesystem extension was not confirmed; check Windows Disk Management",
    "首次清理未成功，检查磁盘状态后重试…":
        "First clean did not succeed; checking the disk state and retrying…",
    "Set-Disk 联机失败：": "Set-Disk online failed: ",
    "读取源卡分区表": "Reading the source card partition table",
    "完整克隆要求目标卡容量 ≥ 源卡": "Full clone requires the target capacity ≥ the source",
    "Power" + "Shell 执行失败: ": "PowerShell failed: ",
    # front-end strings
    "未检测到可用存储卡": "No removable card detected",
    "未检测到可用存储卡，请插入 TF 卡后点击「刷新存储卡」": "No removable card detected; insert a TF card and click “Refresh cards”",
    "分区": "Partition",
    "无分区信息": "No partition info",
    "写入目标": "Target",
    "脱机（刷机前会自动联机）": "offline (will be brought online before flashing)",
    "刷机任务正在进行，请等待完成。": "A flash task is in progress; please wait for it to finish.",
    "正在计算刷机包 MD5，大文件可能需要几十秒，请稍候…": "Computing package MD5; large files may take tens of seconds…",
    "选择刷机包和目标卡后，点击「一键刷机」。": "Choose a package and a target card, then click “One-click flash”.",
    "<b>未检测到可用存储卡</b>，请插入 TF 卡后点击右上角「刷新存储卡」。":
        "<b>No removable card detected</b>; insert a TF card and click “Refresh cards” at the top right.",
    "选择刷机包后显示刷机包信息。": "Package information appears here after you choose a package.",
    "无法读取刷机包": "Cannot read the package",
    "类型": "Type",
    "镜像大小": "Image size",
    "压缩包大小": "Compressed size",
    "数据区起始": "Data area start",
    "修改时间": "Modified",
    "制作时间": "Created",
    "源卡型号": "Source model",
    "源卡容量": "Source capacity",
    "刷机包大小": "Package size",
    "解压后大小": "Uncompressed size",
    "分区：": "Partitions: ",
    "刷机时写入镜像系统区，并新建 banana-data 分区（exFAT）占满目标卡剩余容量。":
        "Flashing writes the image's system area, then creates a banana-data partition (exFAT) filling the remaining card capacity.",
    "点击「一键刷机」将计算刷机包 MD5 并显示确认信息。":
        "Click “One-click flash” to compute the package MD5 and show a confirmation.",
    "读取刷机包信息失败": "Failed to read package information",
    "获取存储卡列表失败：": "Failed to get the card list: ",
    "● 管理员权限": "● Administrator",
    "● 无管理员权限": "● No administrator rights",
    "● 连接服务失败": "● Service unavailable",
    "任务运行中，无法重启": "A task is running; cannot restart",
    "提权失败": "Failed to request elevation",
    "任务运行中，请先完成或取消任务": "A task is running; finish or cancel it first",
    "确定退出 BananaMaker？": "Exit BananaMaker?",
    "BananaMaker 已退出，可以关闭此页面。": "BananaMaker has exited; you can close this tab.",
    "请选择目标卡": "Select a target card",
    "刷机任务正在进行": "A flash task is in progress",
    " 计算 MD5…": " Computing MD5…",
    "一键刷机": "One-click flash",
    "读取刷机包失败：": "Failed to read package: ",
    "未知错误": "Unknown error",
    "请求失败：": "Request failed: ",
    "目标卡（将被覆盖）": "Target card (will be erased)",
    "刷机包": "Package",
    "上的所有分区和数据都将被永久清除，无法恢复！": "all partitions and data on it will be permanently erased and cannot be recovered!",
    "无法开始刷机": "Cannot start flashing",
    "正在刷机": "Flashing",
    "刷机": "Flash",
    "已处理 ": "Processed ",
    "速度 ": "Speed ",
    "剩余约 ": "ETA about ",
    "数据量 ": "Data: ",
    "用时 ": "Elapsed ",
    " 秒": " s",
    " 分 ": "m ",
    " 小时 ": " h ",
    "磁盘 ": "Disk ",
    "刷机完成！引导区已逐字节校验，目标卡可以直接插回掌机使用。":
        "Flash complete! The boot area was verified byte-for-byte; the card is ready to use in the handheld.",
    " 刷机包 MD5：": " Package MD5: ",
    "失败：": "Failed: ",
    "任务已取消。目标卡可能处于未完成状态，请重新刷机。":
        "Task cancelled. The card may be incomplete; please flash it again.",
    "确定取消当前刷机？取消后目标卡可能处于未完成状态，需要重新刷机。":
        "Cancel the current flash? The card may be left incomplete and need re-flashing.",
    "关闭": "Close",
    "取消任务": "Cancel task",
    "取消": "Cancel",
    "开始刷机": "Start flashing",
    "浏览…": "Browse…",
    "刷新存储卡": "Refresh cards",
    "退出程序": "Exit",
    "以管理员身份重启": "Restart as Administrator",
    "当前没有管理员权限，无法写入存储卡。": "No administrator rights; cannot write to the card.",
    "一键刷机 · 确认": "One-click flash · Confirm",
    "请核对刷机包 MD5 与目标卡信息后开始刷机": "Check the package MD5 and target card details before flashing",
    "刷机包 MD5（唯一标识，请与发布者 / QQ群 1060476947 公布的 MD5 核对）":
        "Package MD5 (unique identifier; compare with the MD5 published by the distributor / QQ group 1060476947)",
    "目标卡上的所有分区和数据都将被永久清除！": "All partitions and data on the target card will be permanently erased!",
    "不是有效的刷机包（文件过小）": "Not a valid package (file too small)",
    "；GPT 主表区将在随后重建": "; the primary GPT table is rebuilt afterwards",
    "格式化空数据分区（exFAT）": "Formatting empty data partition (exFAT)",
    "复制数据分区内容（跳过 roms 游戏，保留空目录）":
        "Copying data partition contents (skipping roms games, keeping empty folders)",
    "可能原因：源卡读取错误、坏道或读卡器松动/被拔出。请重新插好读卡器或更换源卡后重试。":
        "Possible causes: source read error, bad sectors, or a loose/unplugged reader. Replug the reader or use another source card.",
    "可能原因：目标卡实际容量小于标称值（虚标/扩容卡）、卡已损坏，或读卡器/USB 松动。":
        "Possible causes: the target card's real capacity is smaller than advertised (fake card), the card is faulty, or the reader/USB connection is loose.",
    "请更换目标卡或读卡器后重试。": "Try another card or reader.",
    "输出路径是一个文件夹，请填写刷机包文件名": "The output path is a folder; enter a package filename",
    "正在归档数据分区内容": "Archiving data partition contents",
    "写入刷机包头与校验值": "Writing the package header and checksums",
}

_EN_RULES = [
    (r"^Power" + r"Shell 执行失败: (.*)$", r"PowerShell failed: \1"),
    (r"^找不到磁盘 (\S+)（可能已被拔出）$", r"Disk \1 not found (it may have been unplugged)"),
    (r"^无法以写入方式打开磁盘 (\d+)：(.*?)。请确认以管理员身份运行，并关闭 DiskGenius、资源管理器窗口等占用该卡的软件。$",
     lambda m: "Cannot open disk %s for writing: %s. Run as Administrator and close apps using the card (DiskGenius, Explorer windows, etc.)." % (m.group(1), m.group(2))),
    (r"^无法打开磁盘 (\d+)：(.*)$", r"Cannot open disk \1: \2"),
    (r"^读取失败：偏移 (\d+) 处提前到达磁盘末尾$", r"Read failed: reached end of disk at offset \1"),
    (r"^写入失败：偏移 (\d+)（设备拒绝写入）$", r"Write failed at offset \1 (device refused the write)"),
    (r"^未找到 GPT 分区表（该磁盘可能不是 GPT 格式）$", r"No GPT partition table found (this disk may not use GPT)"),
    (r"^GPT 头损坏（header size=(\d+)）$", r"Corrupt GPT header (header size=\1)"),
    (r"^不支持的 GPT 参数（entries=(\d+), size=(\d+)）$", r"Unsupported GPT parameters (entries=\1, size=\2)"),
    (r"^GPT 分区表校验失败（CRC 不匹配，已尝试 LBA (.*)）$", r"GPT partition array CRC mismatch (tried LBA \1)"),
    (r"^GPT 中未找到 (.*?) 分区$", r"Partition \1 not found in GPT"),
    (r"^目标卡容量太小，无法容纳数据分区（至少需要 1MB 数据空间）$",
     r"Target card is too small for the data partition (at least 1 MB free required)"),
    (r"^目标卡容量太小，无法容纳系统区与数据分区（数据区至少需要 1 MB 空间）$",
     r"Target card is too small for the system area and data partition (at least 1 MB free required)"),
    (r"^GPT 分区表已满，无法新建 (.*?) 分区$", r"GPT is full; cannot create a \1 partition"),
    (r"^(.*?) 分区：([\d.]+) MB → ([\d.]+) MB（占满目标卡剩余空间）$",
     r"\1 partition: \2 MB → \3 MB (fills the remaining space)"),
    (r"^(.*?) 分区：(新建|重建) ([\d.]+) MB（LBA (\d+)\.\.(\d+)，占满目标卡剩余容量）$",
     lambda m: "%s partition: %s %s MB (LBA %s..%s, fills the remaining card capacity)" % (
         m.group(1), _EN_EXACT.get(m.group(2), m.group(2)), m.group(3), m.group(4), m.group(5))),
    (r"^目标卡 (\d+) 处于只读状态，正在清除只读属性…$", r"Target card \1 is read-only; clearing the read-only attribute…"),
    (r"^目标卡 (\d+) 处于脱机状态，正在尝试联机…$", r"Target card \1 is offline; trying to bring it online…"),
    (r"^目标卡 (\d+) 处于脱机状态且无法自动联机。\n请在「磁盘管理」中右键该磁盘选择「联机」，或拔下读卡器重新插好后再试；若该卡正被 DiskGenius 等工具占用，请先关闭。\n(.*)$",
     r"Target card \1 is offline and could not be brought online automatically.\nRight-click the disk in Disk Management and choose Online, or replug the reader; close DiskGenius or other tools using the card first.\n\2"),
    (r"^无法清理目标卡 (\d+) 的分区表（请关闭 DiskGenius / 资源管理器窗口，确认磁盘为「联机」状态后重试）：\n(.*)$",
     r"Cannot clean the partition table of target card \1 (close DiskGenius / Explorer windows, ensure the disk is Online, then retry):\n\2"),
    (r"^已清除目标卡 (\d+) 的分区表$", r"Cleaned the partition table of target card \1"),
    (r"^(.*?)异常（(.*?)），重新打开磁盘后重试（第 (\d+)/3 次）…$",
     lambda m: "Reopening the disk and retrying after %s error (%s) (attempt %s/3)…" % (
         _en_frag(m.group(1)), m.group(2), m.group(3))),
    (r"^已刷新磁盘 (\d+) 的分区表$", r"Refreshed the partition table of disk \1"),
    (r"^格式化数据分区 (\d+)：(.*)$", r"Formatting data partition \1: \2"),
    (r"^数据分区已格式化为 exFAT（卷标 (.*?)），占满剩余空间$",
     r"Data partition formatted as exFAT (label \1), filling the remaining space"),
    (r"^数据分区格式化失败（系统区已写入成功）：(.*)$", r"Data partition format failed (system area was written successfully): \1"),
    (r"^扩展数据分区文件系统：(.*)$", r"Extending the data partition filesystem: \1"),
    (r"^不是有效的 BananaMaker 刷机包（文件过小）$", r"Not a valid BananaMaker package (file too small)"),
    (r"^不是 BananaMaker 刷机包文件（扩展名 .bnimg / .bnimg.gz）$", r"Not a BananaMaker package file (.bnimg / .bnimg.gz)"),
    (r"^不支持的刷机包版本：(\d+)$", r"Unsupported package version: \1"),
    (r"^精简刷机包头信息无效$", r"Invalid compact package header"),
    (r"^刷机包头信息无效$", r"Invalid package header"),
    (r"^刷机包文件不完整（应为 ([\d.]+) MB）$", r"Incomplete package file (expected \1 MB)"),
    (r"^刷机包文件不存在：(.*)$", r"Package file does not exist: \1"),
    (r"^镜像文件不完整（需要 ([\d.]+) MB，实际只有 ([\d.]+) MB）$", r"Incomplete image (needs \1 MB, file has \2 MB)"),
    (r"^不是有效的系统区镜像（文件只有 ([\d.]+) MB，至少需要 ([\d.]+) MB）$",
     r"Not a valid system image (file is \1 MB, at least \2 MB required)"),
    (r"^这不是 BananaOS 系统区镜像（缺少 boot / banana-root 分区，现有分区：(.*)）$",
     r"Not a BananaOS system image (missing boot / banana-root partitions; found: \1)"),
    (r"^镜像中未找到完整引导程序（idbloader：(.*?)，u-boot FIT：(.*?)）$",
     lambda m: "Incomplete bootloader in the image (idbloader: %s, u-boot FIT: %s)" % (
         _EN_EXACT.get(m.group(1), m.group(1)), _EN_EXACT.get(m.group(2), m.group(2)))),
    (r"^镜像文件不完整：系统区需要 ([\d.]+) MB，镜像只有 ([\d.]+) MB$",
     r"Incomplete image: system area needs \1 MB, image has \2 MB"),
    (r"^原始镜像文件不存在：(.*)$", r"Raw image file does not exist: \1"),
    (r"^镜像文件不完整（需要 ([\d.]+) MB，文件只有 ([\d.]+) MB）$", r"Incomplete image (needs \1 MB, file has \2 MB)"),
    (r"^不是有效的 gzip 压缩包：(.*)$", r"Not a valid gzip archive: \1"),
    (r"^没有可用的盘符可分配给磁盘 (\d+) 的数据分区$", r"No free drive letter for the data partition of disk \1"),
    (r"^为磁盘 (\d+) 的数据分区分配盘符 (.*):$", r"Assigning drive letter \2: to the data partition of disk \1"),
    (r"^无法访问磁盘 (\d+) 的数据分区：(.*)$", r"Cannot access the data partition of disk \1: \2"),
    (r"^数据分区：复制 (\d+) 个文件 / ([\d.]+) MB；跳过 roms 中 (\d+) 个文件（([\d.]+) GB），保留空的 roms 目录结构$",
     r"Data partition: copying \1 files / \2 MB; skipping \3 files in roms (\4 GB), keeping empty roms folders"),
    (r"^数据分区归档：(\d+) 个文件 / ([\d.]+) MB；跳过 roms 中 (\d+) 个文件（([\d.]+) GB），保留空的 roms 目录结构$",
     r"Data partition archive: \1 files / \2 MB; skipping \3 files in roms (\4 GB), keeping empty roms folders"),
    (r"^复制数据文件失败：(.*)（(.*)）$", r"Failed to copy data files: \1 (\2)"),
    (r"^读取数据文件失败：(.*)（(.*)）$", r"Failed to read data files: \1 (\2)"),
    (r"^刷机包归档包含非法路径：(.*)$", r"Package archive contains an illegal path: \1"),
    (r"^数据分区恢复完成：(\d+) 个文件、(\d+) 个目录（roms 保持为空目录）$",
     r"Data partition restored: \1 files, \2 directories (roms kept as empty folders)"),
    (r"^刷机包归档中的路径无效$", r"Invalid path in the package archive"),
    (r"^(.*?)校验失败：目标卡与源数据不一致（首个差异偏移 0x([0-9a-f]+)）$",
     lambda m: "%s verification failed: target card differs from the source data (first difference at offset 0x%s)" % (
         _en_frag(m.group(1)), m.group(2))),
    (r"^(.*?)前 ([\d.]+) MB 已逐字节校验一致（含 idbloader 与 u-boot FIT(.*?)）$",
     lambda m: "%s first %s MB verified byte-for-byte (includes idbloader and u-boot FIT%s)" % (
         _en_frag(m.group(1)), m.group(2), _EN_EXACT.get(m.group(3), m.group(3)))),
    (r"^(.*?)前 ([\d.]+) MB 已逐字节校验一致$",
     lambda m: "%s first %s MB verified byte-for-byte" % (_en_frag(m.group(1)), m.group(2))),
    (r"^写入(.*?) 失败（偏移 ([\d.]+) GB，已写入 ([\d.]+) / ([\d.]+) GB）：(.*)\n可能原因：目标卡实际容量小于标称值（虚标/扩容卡）、卡已损坏，或读卡器/USB 松动。请更换目标卡或读卡器后重试。$",
     lambda m: "Write to %s failed (at %.3f GB, written %.2f / %.2f GB): %s\nPossible causes: the target card's real capacity is smaller than advertised (fake card), the card is faulty, or the reader/USB connection is loose. Try another card or reader." % (
         _en_frag(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(4)), m.group(5))),
    (r"^写入(.*?)失败（偏移 ([\d.]+) GB，已写入 ([\d.]+) / ([\d.]+) GB）：(.*)\n可能原因：(.*)请更换目标卡或读卡器后重试。$",
     lambda m: "Write to %s failed (at %s GB, written %s / %s GB): %s\nPossible causes: the target card's real capacity is smaller than advertised (fake card), the card is faulty, or the reader/USB connection is loose. Try another card or reader." % (
         _en_frag(m.group(1)), m.group(2), m.group(3), m.group(4), _en_msg(m.group(5)))),
    (r"^刷机包：%s，%s，源卡 %s，载荷 ([\d.]+) MB(.*)$", r"Package: \1, \2, source \3, payload \4 MB\5"),
    (r"^刷机包系统区 SHA-256 校验失败，文件可能已损坏，已中止（未改动目标卡）$",
     r"Package system SHA-256 check failed; the file may be corrupt. Aborted (target card untouched)"),
    (r"^刷机包数据归档 SHA-256 校验失败，文件可能已损坏，已中止（未改动目标卡）$",
     r"Package data archive SHA-256 check failed; the file may be corrupt. Aborted (target card untouched)"),
    (r"^刷机包 SHA-256 校验失败，文件可能已损坏，已中止（未改动目标卡）$",
     r"Package SHA-256 check failed; the file may be corrupt. Aborted (target card untouched)"),
    (r"^刷机包中没有 (.*?) 分区，无法恢复为可启动系统$", r"Package has no \1 partition; cannot restore a bootable system"),
    (r"^目标卡容量太小，放不下刷机包中的系统区$", r"Target card is too small for the system area in the package"),
    (r"^完整刷机包恢复到目标卡要求容量 ≥ 源卡（目标 ([\d.]+) GB < 源 ([\d.]+) GB）$",
     r"Restoring a full package requires target capacity ≥ source (target \1 GB < source \2 GB)"),
    (r"^目标卡容量不足以容纳刷机包中的数据分区$", r"Target card is too small for the data partition in the package"),
    (r"^目标卡实际容量 ([\d.]+) GB$", r"Target card actual capacity \1 GB"),
    (r"^目标卡实际容量 ([\d.]+) GB 小于刷机包载荷 ([\d.]+) GB，无法完整写入，请更换容量足够的正品卡$",
     r"Target card actual capacity \1 GB is smaller than the package payload \2 GB; use a larger genuine card"),
    (r"^目标卡实际容量 ([\d.]+) GB 小于镜像系统区 ([\d.]+) GB，无法完整写入，请更换容量足够的正品卡$",
     r"Target card actual capacity \1 GB is smaller than the image system area \2 GB; use a larger genuine card"),
    (r"^镜像：(.*?)，(.*?)，系统区 ([\d.]+) MB（(\d+) 个分区：(.*?)）$", r"Image: \1, \2, system area \3 MB (\4 partitions: \5)"),
    (r"^镜像恢复完成：系统区已写入并通过引导区逐字节校验，(.*?) 分区已新建/exFAT 格式化并占满目标卡剩余容量$",
     r"Image restore complete: system area written and boot area verified byte-for-byte; \1 partition created/formatted as exFAT, filling the remaining card capacity"),
    (r"^刷机包恢复完成：系统区已写入并通过引导校验，数据分区已占满目标卡剩余容量$",
     r"Package restore complete: system area written and boot area verified; data partition fills the remaining card capacity"),
    (r"^完整刷机包恢复完成，数据分区已占满目标卡剩余容量$",
     r"Full package restore complete; the data partition fills the remaining card capacity"),
    (r"^gzip 刷机包：(.*?)（([\d.]+) MB），先解压到临时文件再刷写$", r"gzip package: \1 (\2 MB); decompressing to a temporary file before flashing"),
    (r"^gzip 解压完成：([\d.]+) MB，(.*)$", r"gzip decompression complete: \1 MB, \2"),
    (r"^解压 gzip 刷机包失败：(.*)，文件可能已损坏$", r"Failed to decompress the gzip package: \1; the file may be corrupt"),
    (r"^正在解压刷机包（gzip）(\d+)%$", r"Decompressing package (gzip) \1%"),
    (r"^刷机包 MD5 与确认时不一致，文件可能已被替换或修改，已中止。\n确认时 MD5：(.*)\n当前文件 MD5：(.*)$",
     r"Package MD5 differs from the confirmed value; the file may have been replaced or modified. Aborted.\nConfirmed MD5: \1\nCurrent MD5: \2"),
    (r"^选择刷机包 \((.*)\)$", r"Select a package (\1)"),
    (r"^一键刷机 · (.*)$", lambda m: "One-click flash · " + _en_msg(m.group(1))),
    (r"^(.+?)前 ([\d.]+) MB 已逐字节校验一致（含 idbloader 与 u-boot FIT(.*?)）$",
     lambda m: "%s first %s MB verified byte-for-byte (includes idbloader and u-boot FIT%s)" % (
         _en_frag(m.group(1)), m.group(2), _EN_EXACT.get(m.group(3), m.group(3)))),
]

_EN_FRAG = (
    # common Windows error fragments embedded in messages
    ("写入引导区", "Boot area write"), ("拒绝访问", "Access denied"),
    ("设备未就绪", "The device is not ready"),
    ("参数错误", "Invalid parameter"), ("文件不存在", "File not found"),
    # long UI fragments first (they contain HTML markup, so exact matching cannot apply)
    ("刷机时写入镜像系统区，并新建 banana-data 分区（exFAT）占满目标卡剩余容量。",
     "Flashing writes the image's system area, then creates a banana-data partition (exFAT) filling the remaining card capacity."),
    ("未检测到可用存储卡，请插入 TF 卡后点击「刷新存储卡」",
     "No removable card detected; insert a TF card and click “Refresh cards”"),
    ("）；点击「一键刷机」将计算刷机包 MD5 并显示确认信息。",
     "); click “One-click flash” to compute the package MD5 and show a confirmation."),
    ("）上的所有分区和数据都将被永久清除，无法恢复！",
     ") all partitions and data on it will be permanently erased and cannot be recovered!"),
    ("脱机（刷机前会自动联机）", "offline (brought online before flashing)"),
    ("目标卡（将被覆盖）", "Target card (will be erased)"),
    ("点击「一键刷机」将计算刷机包 MD5 并显示确认信息。",
     "Click “One-click flash” to compute the package MD5 and show a confirmation."),
    ("BananaMaker 已退出，可以关闭此页面。", "BananaMaker has exited; you can close this tab."),
    ("读取刷机包信息失败", "Failed to read package information"),
    ("将把刷机包写入", "Writing the package to"),
    ("未检测到可用存储卡", "No removable card detected"),
    ("压缩包大小", "Compressed size"),
    ("解压后大小", "Uncompressed size"),
    ("刷机包大小", "Package size"),
    ("源卡型号", "Source model"),
    ("镜像大小", "Image size"),
    ("数据区起始", "Data area start"),
    ("修改时间", "Modified"),
    ("制作时间", "Created"),
    ("写入目标", "Target"),
    ("无分区信息", "No partition info"),
    ("已处理 ", "Processed "),
    ("剩余约 ", "ETA about "),
    ("数据量 ", "Data: "),
    ("速度 ", "Speed "),
    ("用时 ", "Elapsed "),
    (" 计算 MD5…", " Computing MD5…"),
    (" 分", " m"),
    ("磁盘 ", "Disk "),
    ("分区：", "Partitions: "),
    ("类型", "Type"),
    ("「", "“"), ("」", "”"),
    ("刷机包 MD5", "Package MD5"), ("刷机包", "package"), ("原始镜像", "raw image"),
    ("系统区镜像", "system image"), ("镜像", "image"), ("目标卡", "target card"),
    ("源卡", "source card"), ("分区表", "partition table"), ("数据分区", "data partition"),
    ("系统区", "system area"), ("引导程序", "bootloader"), ("引导区", "boot area"),
    ("归档", "archive"), ("文件", "file"), ("磁盘", "disk"), ("容量", "capacity"),
    ("校验", "verify"), ("读取", "read"), ("写入", "write"), ("失败", "failed"),
    ("错误", "error"), ("完成", "complete"), ("无法", "cannot"), ("不足", "insufficient"),
    ("正在", ""), ("已", ""), ("请", ""), ("，", ", "), ("。", ". "),
    ("（", "("), ("）", ")"), ("：", ": "), ("、", ", "),
)


def _en_frag(s):
    s = (s or "").strip()
    out = _EN_EXACT.get(s, s)
    if out == s:
        for zh, en in _EN_FRAG:
            out = out.replace(zh, en)
    return out


def _en_msg(s):
    if not isinstance(s, str) or not s:
        return s
    if s in _EN_EXACT:
        return _EN_EXACT[s]
    for pat, repl in _EN_RULES:
        m = _re.match(pat, s, _re.S)
        if m:
            out = repl(m) if callable(repl) else m.expand(repl)
            # captured groups may contain Windows error text such as 拒绝访问
            if _re.search(r"[\u4e00-\u9fff]", out):
                for zh, en in _EN_FRAG:
                    out = out.replace(zh, en)
            return out
    out = s
    for zh, en in _EN_FRAG:
        out = out.replace(zh, en)
    return out


def _tr(s, lang):
    return _en_msg(s) if lang == "en" else s


def _tr_log(line, lang):
    if lang != "en" or not isinstance(line, str):
        return line
    m = _re.match(r"^(\[\d\d:\d\d:\d\d\] )(.*)$", line, _re.S)
    return m.group(1) + _en_msg(m.group(2)) if m else _en_msg(line)


def _localize(res, lang):
    if lang != "en" or not isinstance(res, dict):
        return res
    if isinstance(res.get("error"), str):
        res["error"] = _en_msg(res["error"])
    info = res.get("info")
    if isinstance(info, dict) and isinstance(info.get("mode_name"), str):
        info["mode_name"] = _en_msg(info["mode_name"])
    return res


# --------------------------------------------------------------------------
# Package MD5 (shown for reference; any valid package may be flashed)
# --------------------------------------------------------------------------

_MD5_CACHE = {}
_MD5_LOCK = threading.Lock()


def file_md5(path: str, use_cache: bool = True) -> str:
    """MD5 of the whole package file (same value as `certutil -hashfile x MD5`)."""
    st = os.stat(path)
    key = (os.path.abspath(path), int(st.st_size), int(st.st_mtime_ns))
    if use_cache:
        with _MD5_LOCK:
            cached = _MD5_CACHE.get(key)
        if cached:
            return cached
    h = hashlib.md5()
    with open(path, "rb") as f:
        while True:
            buf = f.read(4 * 1024 * 1024)
            if not buf:
                break
            h.update(buf)
    digest = h.hexdigest()
    with _MD5_LOCK:
        _MD5_CACHE[key] = digest
    return digest


# --------------------------------------------------------------------------
# Basic helpers
# --------------------------------------------------------------------------

class Cancelled(Exception):
    pass


def is_admin() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _decode_console(data: bytes) -> str:
    for enc in ("utf-8", "mbcs", "gbk"):
        try:
            return data.decode(enc)
        except Exception:
            continue
    return data.decode("utf-8", "replace")


def _run_hidden(args, timeout=120):
    si = subprocess.STARTUPINFO()
    si.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    return subprocess.run(
        args,
        capture_output=True,
        timeout=timeout,
        creationflags=CREATE_NO_WINDOW,
        startupinfo=si,
    )


def run_powershell(script: str, timeout=60) -> str:
    enc = base64.b64encode(script.encode("utf-16-le")).decode("ascii")
    r = _run_hidden(
        ["powershell.exe", "-NoProfile", "-NonInteractive",
         "-ExecutionPolicy", "Bypass", "-EncodedCommand", enc],
        timeout=timeout,
    )
    out = _decode_console(r.stdout)
    if r.returncode != 0:
        err = _decode_console(r.stderr)
        raise RuntimeError("PowerShell 执行失败: " + (err or out).strip()[:500])
    return out


# --------------------------------------------------------------------------
# Disk enumeration (PowerShell Get-Disk / Get-Partition / Get-Volume)
# --------------------------------------------------------------------------

_PS_LIST_DISKS = r"""
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
$vols = @{}
foreach ($v in (Get-Volume -ErrorAction SilentlyContinue)) {
  $dl = [string]$v.DriveLetter
  if ($dl -match '^[A-Za-z]$') { $vols[$dl.ToUpper()] = $v }
}
$partsByDisk = @{}
foreach ($p in (Get-Partition -ErrorAction SilentlyContinue | Sort-Object DiskNumber, PartitionNumber)) {
  $dl = [string]$p.DriveLetter
  $vol = $null
  if ($dl -match '^[A-Za-z]$') { $vol = $vols[$dl.ToUpper()] }
  $obj = [pscustomobject]@{
    number = [int]$p.PartitionNumber
    letter = if ($dl -match '^[A-Za-z]$') { $dl.ToUpper() } else { '' }
    offset = [int64]$p.Offset
    size   = [int64]$p.Size
    label  = if ($vol) { [string]$vol.FileSystemLabel } else { '' }
    fs     = if ($vol) { [string]$vol.FileSystem } else { '' }
  }
  if (-not $partsByDisk.ContainsKey($p.DiskNumber)) { $partsByDisk[$p.DiskNumber] = New-Object System.Collections.ArrayList }
  [void]$partsByDisk[$p.DiskNumber].Add($obj)
}
$out = @()
foreach ($d in (Get-Disk | Sort-Object Number)) {
  $parts = @()
  if ($partsByDisk.ContainsKey($d.Number)) { $parts = @($partsByDisk[$d.Number]) }
  $out += [pscustomobject]@{
    number     = [int]$d.Number
    model      = [string]$d.FriendlyName
    size       = [int64]$d.Size
    bus        = [string]$d.BusType
    health     = [string]$d.HealthStatus
    system     = [bool]$d.IsSystem
    boot       = [bool]$d.IsBoot
    offline    = ([string]$d.OperationalStatus -eq 'Offline')
    style      = [string]$d.PartitionStyle
    partitions = $parts
  }
}
ConvertTo-Json -InputObject $out -Depth 5 -Compress
"""


def list_disks():
    raw = run_powershell(_PS_LIST_DISKS).strip()
    if not raw:
        return []
    data = json.loads(raw)
    if isinstance(data, dict):
        data = [data]
    disks = []
    for d in data:
        d["size"] = int(d.get("size") or 0)
        d["number"] = int(d.get("number"))
        parts = d.get("partitions") or []
        if isinstance(parts, dict):
            parts = [parts]
        for p in parts:
            p["number"] = int(p.get("number") or 0)
            p["offset"] = int(p.get("offset") or 0)
            p["size"] = int(p.get("size") or 0)
            p["letter"] = (p.get("letter") or "").strip()
            p["label"] = (p.get("label") or "").strip()
            p["fs"] = (p.get("fs") or "").strip()
        d["partitions"] = parts
        d["system"] = bool(d.get("system"))
        d["boot"] = bool(d.get("boot"))
        d["removable"] = str(d.get("bus") or "") in ("USB", "SD", "MMC")
        d["selectable"] = (d["removable"] and (not d["system"]) and (not d["boot"])
                           and d["size"] >= 16 * 1024 * 1024)
        disks.append(d)
    return disks


def find_disk_info(disks, number):
    for d in disks:
        if int(d["number"]) == int(number):
            return d
    raise RuntimeError("找不到磁盘 %s（可能已被拔出）" % number)


# --------------------------------------------------------------------------
# Raw disk I/O
# --------------------------------------------------------------------------

def _disk_path(n: int) -> str:
    return r"\\.\PhysicalDrive%d" % int(n)


def open_disk(n: int, write: bool) -> int:
    flags = os.O_BINARY | (os.O_RDWR if write else os.O_RDONLY)
    last_err = None
    for attempt in range(6):
        try:
            return os.open(_disk_path(n), flags)
        except OSError as e:
            last_err = e
            time.sleep(0.5)
    if write:
        raise RuntimeError(
            "无法以写入方式打开磁盘 %d：%s。请确认以管理员身份运行，"
            "并关闭 DiskGenius、资源管理器窗口等占用该卡的软件。" % (n, last_err)
        )
    raise RuntimeError("无法打开磁盘 %d：%s" % (n, last_err))


def read_exact_at(fd: int, offset: int, size: int) -> bytes:
    os.lseek(fd, offset, 0)
    out = bytearray()
    while len(out) < size:
        chunk = os.read(fd, min(1024 * 1024, size - len(out)))
        if not chunk:
            raise IOError("读取失败：偏移 %d 处提前到达磁盘末尾" % (offset + len(out)))
        out += chunk
    return bytes(out)


def write_exact_at(fd: int, offset: int, data) -> None:
    os.lseek(fd, offset, 0)
    view = memoryview(data)
    done = 0
    while done < len(view):
        n = os.write(fd, view[done:done + CHUNK])
        if n <= 0:
            raise IOError("写入失败：偏移 %d（设备拒绝写入）" % (offset + done))
        done += n


def _io_err(e: OSError) -> str:
    wn = getattr(e, "winerror", None)
    if wn:
        return "[WinError %d] %s" % (wn, e.strerror or str(e))
    return str(e)


def disk_length_bytes(fd: int):
    """Actual capacity (bytes) reported by the device behind an open disk handle."""
    try:
        import msvcrt
        handle = msvcrt.get_osfhandle(fd)
        k32 = ctypes.windll.kernel32
        k32.DeviceIoControl.argtypes = [
            ctypes.c_void_p, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_uint32,
            ctypes.c_void_p, ctypes.c_uint32, ctypes.POINTER(ctypes.c_uint32), ctypes.c_void_p,
        ]
        k32.DeviceIoControl.restype = ctypes.c_int
        buf = ctypes.create_string_buffer(8)
        ret = ctypes.c_uint32(0)
        # IOCTL_DISK_GET_LENGTH_INFO = 0x0007405C
        ok = k32.DeviceIoControl(ctypes.c_void_p(handle), 0x0007405C, None, 0,
                                 buf, 8, ctypes.byref(ret), None)
        if not ok:
            return None
        return int(ctypes.c_int64.from_buffer(buf).value)
    except Exception:
        return None


def _raw_capacity(n: int):
    """Open disk n read-only and query the device's real length in bytes."""
    try:
        fd = open_disk(n, write=False)
    except Exception:
        return None
    try:
        return disk_length_bytes(fd)
    finally:
        try:
            os.close(fd)
        except Exception:
            pass


# --------------------------------------------------------------------------
# GPT parsing / adaptation
# --------------------------------------------------------------------------

def parse_gpt_reader(reader) -> dict:
    """reader(offset, size) -> bytes, offsets relative to start of disk."""
    hdr = reader(SECTOR, SECTOR)
    if hdr[:8] != b"EFI PART":
        raise RuntimeError("未找到 GPT 分区表（该磁盘可能不是 GPT 格式）")
    hsz = struct.unpack_from("<I", hdr, 12)[0]
    if hsz < 92 or hsz > SECTOR:
        raise RuntimeError("GPT 头损坏（header size=%d）" % hsz)
    ent_lba = struct.unpack_from("<Q", hdr, 72)[0]
    num = struct.unpack_from("<I", hdr, 80)[0]
    esz = struct.unpack_from("<I", hdr, 84)[0]
    if not (1 <= num <= 512 and 128 <= esz <= 2048):
        raise RuntimeError("不支持的 GPT 参数（entries=%d, size=%d）" % (num, esz))
    total = num * esz
    ent_crc = struct.unpack_from("<I", hdr, 88)[0]
    alt_lba = struct.unpack_from("<Q", hdr, 32)[0]
    ent_sectors = (total + SECTOR - 1) // SECTOR
    # Some factory BananaOS cards have a header whose partition_entry_lba field
    # points elsewhere while the real entries (matching entries CRC) sit at
    # LBA 2.  Try header field, canonical LBA 2 and the backup array.
    candidates = [("header", ent_lba), ("lba2", 2), ("backup", alt_lba - ent_sectors)]
    ent_data = None
    used_lba = None
    seen = set()
    for _label, lba in candidates:
        if lba <= 0 or lba in seen:
            continue
        seen.add(lba)
        if lba == ent_lba:
            try:
                blk = reader(lba * SECTOR, total)
            except Exception:
                continue
        else:
            try:
                blk = reader(lba * SECTOR, total)
            except Exception:
                continue
        if (zlib.crc32(blk) & 0xFFFFFFFF) == ent_crc:
            ent_data = blk
            used_lba = lba
            break
    if ent_data is None:
        raise RuntimeError("GPT 分区表校验失败（CRC 不匹配，已尝试 LBA %s）" %
                           ", ".join(str(x) for x in sorted(seen)))
    parts = []
    for i in range(num):
        e = ent_data[i * esz:(i + 1) * esz]
        if e[:16] == b"\x00" * 16:
            continue
        first, last = struct.unpack_from("<QQ", e, 32)
        name = e[56:128].decode("utf-16-le", "ignore").split("\x00")[0]
        parts.append({
            "index": i,
            "number": i + 1,
            "first_lba": first,
            "last_lba": last,
            "name": name,
        })
    return {
        "header": hdr,
        "entries": ent_data,
        "ent_lba": 2,              # normalized primary entries location on write
        "src_ent_lba": used_lba,
        "num": num,
        "esz": esz,
        "hsz": hsz,
        "last_usable": struct.unpack_from("<Q", hdr, 48)[0],
        "parts": parts,
    }


def parse_gpt_disk(fd: int) -> dict:
    return parse_gpt_reader(lambda off, size: read_exact_at(fd, off, size))


def find_part(gpt: dict, name: str):
    low = name.lower()
    for i, p in enumerate(gpt["parts"]):
        if p["name"].lower() == low:
            return i
    return None


def gpt_entries_sectors(gpt: dict) -> int:
    return (gpt["num"] * gpt["esz"] + SECTOR - 1) // SECTOR


def adapt_gpt(gpt: dict, target_total: int, new_guid: bytes,
              extend_data: bool, data_idx: int, log_fn=None) -> dict:
    """Return primary header, backup header, entries bytes, locations.

    extend_data=True always stretches the data partition (banana-data) to the
    last usable LBA of the target disk, so different TF card sizes work.
    """
    hdr = bytearray(gpt["header"])
    entries = bytearray(gpt["entries"])
    num, esz, hsz = gpt["num"], gpt["esz"], gpt["hsz"]
    ent_sectors = gpt_entries_sectors(gpt)
    last_usable = target_total - 2 - ent_sectors
    b_ent_lba = last_usable + 1

    if extend_data:
        if data_idx is None:
            raise RuntimeError("GPT 中未找到 %s 分区" % DATA_PART_NAME)
        part = gpt["parts"][data_idx]
        if part["first_lba"] <= 0 or last_usable < part["first_lba"] + 2048:
            raise RuntimeError("目标卡容量太小，无法容纳数据分区（至少需要 1MB 数据空间）")
        struct.pack_into("<Q", entries, part["index"] * esz + 40, last_usable)
        if log_fn:
            old_mb = (part["last_lba"] - part["first_lba"] + 1) * SECTOR / 1048576.0
            new_mb = (last_usable - part["first_lba"] + 1) * SECTOR / 1048576.0
            log_fn("%s 分区：%.1f MB → %.1f MB（占满目标卡剩余空间）" % (
                DATA_PART_NAME, old_mb, new_mb))

    # Primary header (always normalize primary entries to LBA 2)
    struct.pack_into("<I", hdr, 88, zlib.crc32(entries) & 0xFFFFFFFF)
    struct.pack_into("<Q", hdr, 72, 2)
    struct.pack_into("<Q", hdr, 24, 1)
    struct.pack_into("<Q", hdr, 32, target_total - 1)
    struct.pack_into("<Q", hdr, 48, last_usable)
    hdr[56:72] = new_guid
    struct.pack_into("<I", hdr, 16, 0)
    struct.pack_into("<I", hdr, 16, zlib.crc32(bytes(hdr[:hsz])) & 0xFFFFFFFF)

    # Backup header
    bhdr = bytearray(hdr)
    struct.pack_into("<Q", bhdr, 24, target_total - 1)
    struct.pack_into("<Q", bhdr, 32, 1)
    struct.pack_into("<Q", bhdr, 72, b_ent_lba)
    struct.pack_into("<I", bhdr, 16, 0)
    struct.pack_into("<I", bhdr, 16, zlib.crc32(bytes(bhdr[:hsz])) & 0xFFFFFFFF)

    ent_write = bytes(entries)
    padded = ent_sectors * SECTOR
    if len(ent_write) < padded:
        ent_write += b"\x00" * (padded - len(ent_write))
    return {
        "primary": bytes(hdr),
        "backup": bytes(bhdr),
        "entries": ent_write,
        "ent_lba": 2,
        "b_ent_lba": b_ent_lba,
        "last_usable": last_usable,
        "target_total": target_total,
    }


DATA_TYPE_GUID = uuid.UUID("ebd0a0a2-b9e5-4433-87c0-68b6b72699c7").bytes_le


def _assemble_gpt(gpt: dict, entries: bytearray, target_total: int,
                  new_guid: bytes) -> dict:
    """Build primary/backup GPT headers and padded entries for target_total."""
    hdr = bytearray(gpt["header"])
    hsz = gpt["hsz"]
    ent_sectors = gpt_entries_sectors(gpt)
    last_usable = target_total - 2 - ent_sectors
    b_ent_lba = last_usable + 1

    struct.pack_into("<I", hdr, 88, zlib.crc32(entries) & 0xFFFFFFFF)
    struct.pack_into("<Q", hdr, 72, 2)
    struct.pack_into("<Q", hdr, 24, 1)
    struct.pack_into("<Q", hdr, 32, target_total - 1)
    struct.pack_into("<Q", hdr, 48, last_usable)
    hdr[56:72] = new_guid
    struct.pack_into("<I", hdr, 16, 0)
    struct.pack_into("<I", hdr, 16, zlib.crc32(bytes(hdr[:hsz])) & 0xFFFFFFFF)

    bhdr = bytearray(hdr)
    struct.pack_into("<Q", bhdr, 24, target_total - 1)
    struct.pack_into("<Q", bhdr, 32, 1)
    struct.pack_into("<Q", bhdr, 72, b_ent_lba)
    struct.pack_into("<I", bhdr, 16, 0)
    struct.pack_into("<I", bhdr, 16, zlib.crc32(bytes(bhdr[:hsz])) & 0xFFFFFFFF)

    ent_write = bytes(entries)
    padded = ent_sectors * SECTOR
    if len(ent_write) < padded:
        ent_write += b"\x00" * (padded - len(ent_write))
    return {
        "primary": bytes(hdr),
        "backup": bytes(bhdr),
        "entries": ent_write,
        "ent_lba": 2,
        "b_ent_lba": b_ent_lba,
        "last_usable": last_usable,
        "target_total": target_total,
    }


def build_repair_gpt(gpt: dict, target_total: int, new_guid: bytes,
                     data_first: int, log_fn=None) -> dict:
    """Rebuild GPT for a raw-image flash: keep the system partitions from gpt and
    add / resize banana-data from data_first to the last usable LBA."""
    esz = gpt["esz"]
    num = gpt["num"]
    entries = bytearray(gpt["entries"])
    ent_sectors = gpt_entries_sectors(gpt)
    last_usable = target_total - 2 - ent_sectors
    if data_first <= 0 or last_usable < data_first + 2048:
        raise RuntimeError("目标卡容量太小，无法容纳系统区与数据分区（数据区至少需要 1 MB 空间）")
    idx = find_part(gpt, DATA_PART_NAME)
    if idx is not None:
        slot = gpt["parts"][idx]["index"]
        struct.pack_into("<QQ", entries, slot * esz + 32, data_first, last_usable)
        created = False
    else:
        slot = None
        for i in range(num):
            if entries[i * esz:i * esz + 16] == b"\x00" * 16:
                slot = i
                break
        if slot is None:
            raise RuntimeError("GPT 分区表已满，无法新建 %s 分区" % DATA_PART_NAME)
        e = bytearray(esz)
        e[0:16] = DATA_TYPE_GUID
        e[16:32] = uuid.uuid4().bytes_le
        struct.pack_into("<QQQ", e, 32, data_first, last_usable, 0)
        nm = DATA_PART_NAME.encode("utf-16-le")
        e[56:56 + len(nm)] = nm[:72]
        entries[slot * esz:(slot + 1) * esz] = e
        created = True
    if log_fn:
        mb = (last_usable - data_first + 1) * SECTOR / 1048576.0
        log_fn("%s 分区：%s %.1f MB（LBA %d..%d，占满目标卡剩余容量）" % (
            DATA_PART_NAME, "新建" if created else "重建", mb, data_first, last_usable))
    res = _assemble_gpt(gpt, entries, target_total, new_guid)
    res["data_part_no"] = slot + 1
    res["data_created"] = created
    res["data_first_lba"] = data_first
    res["data_last_lba"] = last_usable
    return res


def write_adapted_gpt(fd: int, adapted: dict) -> None:
    write_exact_at(fd, SECTOR, adapted["primary"])
    write_exact_at(fd, adapted["ent_lba"] * SECTOR, adapted["entries"])
    write_exact_at(fd, adapted["b_ent_lba"] * SECTOR, adapted["entries"])
    write_exact_at(fd, (adapted["target_total"] - 1) * SECTOR, adapted["backup"])


# --------------------------------------------------------------------------
# diskpart helpers
# --------------------------------------------------------------------------

def _diskpart(lines, timeout=180) -> str:
    fd, path = tempfile.mkstemp(prefix="bnc_dp_", suffix=".txt")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(("\r\n".join(lines) + "\r\n").encode("ascii"))
        r = _run_hidden(["diskpart", "/s", path], timeout=timeout)
        out = _decode_console(r.stdout + r.stderr)
        return out
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


_DP_ERROR_WORDS = ("错误", "失败", "error", "failed", "denied", "无法", "拒绝")

# Some diskpart commands on removable disks are harmless no-ops but still print a
# "Virtual Disk Service error" block (the `noerr` flag does not always suppress it).
# e.g. `online disk noerr` on an already-online card prints "该磁盘已联机".
_DP_BENIGN_REASONS = (
    "该磁盘已联机",
    "该磁盘已经联机",
    "already online",
    "disk is already online",
    "the disk is already online",
)


def _dp_has_error(out: str) -> bool:
    """Return True only for real diskpart failures (ignores benign no-op messages)."""
    lines = [ln.strip() for ln in out.splitlines()]
    for i, ln in enumerate(lines):
        if not ln:
            continue
        low = ln.lower()
        if not any(w in low for w in _DP_ERROR_WORDS):
            continue
        # A VDS error header ("虚拟磁盘服务错误:" / "Virtual Disk Service error:") is
        # followed by the reason on the next non-empty line; skip benign reasons.
        nxt = ""
        for j in range(i + 1, len(lines)):
            if lines[j]:
                nxt = lines[j].lower()
                break
        if any(r in nxt for r in _DP_BENIGN_REASONS):
            continue
        return True
    return False


def _clean_dp_output(out: str) -> str:
    lines = [ln.rstrip() for ln in out.splitlines()]
    lines = [ln for ln in lines if ln.strip() and not ln.startswith("-")]
    return "\n".join(lines)


def _disk_head_cleared(n: int) -> bool:
    """Physical check: no MBR signature and no GPT header left at the start of disk n."""
    for attempt in range(5):
        try:
            fd = open_disk(n, write=False)
            try:
                data = read_exact_at(fd, 0, 2 * SECTOR)
            finally:
                os.close(fd)
            return data[510:512] != b"\x55\xaa" and b"EFI PART" not in data[SECTOR:2 * SECTOR]
        except Exception:
            time.sleep(0.4)
    return False


def _disk_attr(n: int):
    """Return (is_offline, is_readonly) from Get-Disk, or (None, None) if unknown."""
    try:
        out = run_powershell(
            "$ErrorActionPreference='SilentlyContinue';"
            "$d=Get-Disk -Number %d;" % n +
            "if ($d) { Write-Output ('{0},{1}' -f [int]$d.IsOffline, [int]$d.IsReadOnly) }",
            timeout=30)
    except Exception:
        return None, None
    for ln in out.splitlines():
        parts = ln.strip().split(",")
        if len(parts) == 2 and parts[0] in ("0", "1") and parts[1] in ("0", "1"):
            return parts[0] == "1", parts[1] == "1"
    return None, None


def _ensure_disk_online(n: int, job):
    """Bring an offline / read-only disk back to a usable state before writing."""
    off, ro = _disk_attr(n)
    if off is None:
        return
    if ro:
        job.log("目标卡 %d 处于只读状态，正在清除只读属性…" % n)
        _diskpart([f"select disk {n}", "attributes disk clear readonly noerr"], timeout=60)
        time.sleep(0.3)
    if not off:
        return
    job.log("目标卡 %d 处于脱机状态，正在尝试联机…" % n)
    out = _diskpart([f"select disk {n}", "online disk noerr"], timeout=60)
    time.sleep(0.6)
    off2, _ = _disk_attr(n)
    if off2:
        # DiskPart cannot always bring a removable/SD-backed disk online; PowerShell can.
        try:
            run_powershell(
                "$ErrorActionPreference='Stop';"
                "Set-Disk -Number %d -IsOffline $false" % n, timeout=60)
        except Exception as e:
            job.log("Set-Disk 联机失败：%s" % str(e)[:200])
        time.sleep(0.6)
        off3, _ = _disk_attr(n)
        if off3:
            raise RuntimeError(
                "目标卡 %d 处于脱机状态且无法自动联机。\n"
                "请在「磁盘管理」中右键该磁盘选择「联机」，或拔下读卡器重新插好后再试；"
                "若该卡正被 DiskGenius 等工具占用，请先关闭。\n%s"
                % (n, _clean_dp_output(out)[-200:]))


def wipe_target(n: int, job):
    out = _diskpart([f"select disk {n}", "clean"], timeout=120)
    if _dp_has_error(out) and not _disk_head_cleared(n):
        # Retry step by step; each step may report a harmless VDS message, so the
        # final decision is made from the real on-disk state, not from the text.
        job.log("首次清理未成功，检查磁盘状态后重试…")
        _ensure_disk_online(n, job)
        _diskpart([f"select disk {n}", "attributes disk clear readonly noerr"], timeout=90)
        time.sleep(0.4)
        out2 = _diskpart([f"select disk {n}", "clean"], timeout=120)
        if _dp_has_error(out2) and not _disk_head_cleared(n):
            raise RuntimeError(
                "无法清理目标卡 %d 的分区表（请关闭 DiskGenius / 资源管理器窗口，"
                "确认磁盘为「联机」状态后重试）：\n%s"
                % (n, _clean_dp_output(out2))
            )
    job.log("已清除目标卡 %d 的分区表" % n)
    # Give Windows a moment to finish dismounting the old volumes before we write.
    time.sleep(1.0)


def _reopen_disk(fd: int, n: int, write: bool) -> int:
    """Close a stale raw-disk handle and open a fresh one (after USB re-enumeration)."""
    try:
        os.close(fd)
    except Exception:
        pass
    time.sleep(1.0)
    return open_disk(n, write)


def _io_with_retry(job, fd: int, disk_no, write: bool, label: str, fn):
    """Run fn(fd) (a raw-disk read/write); on transient errors reopen the disk and retry."""
    last = None
    for attempt in range(4):
        try:
            return fn(fd), fd
        except OSError as e:
            last = e
            if disk_no is None or attempt >= 3:
                break
            job.log("%s异常（%s），重新打开磁盘后重试（第 %d/3 次）…" % (
                label, _io_err(e), attempt + 1))
            fd = _reopen_disk(fd, disk_no, write)
    raise last


def rescan_disk(n: int, job=None):
    out = _diskpart([f"select disk {n}", "rescan"], timeout=90)
    if job:
        job.log("已刷新磁盘 %d 的分区表" % n)
    time.sleep(1.2)
    return out


def _volume_matches(disk_no: int, part_no: int, want_fs=None, want_label=None) -> bool:
    try:
        d = find_disk_info(list_disks(), disk_no)
    except Exception:
        return False
    for p in d["partitions"]:
        if int(p["number"]) == int(part_no):
            ok = True
            if want_fs and p["fs"].lower() != want_fs.lower():
                ok = False
            if want_label and p["label"].upper() != want_label.upper():
                ok = False
            return ok
    return False


def format_data_partition(n: int, part_no: int, job):
    """Format banana-data as exFAT label BANANA (system clone target)."""
    last_out = ""
    for attempt in range(3):
        out = _diskpart([
            f"select disk {n}",
            f"select partition {part_no}",
            f"format fs=exfat label={DATA_LABEL} quick",
        ], timeout=240)
        last_out = _clean_dp_output(out)
        job.log("格式化数据分区 %d：%s" % (part_no, last_out.replace("\n", " ")[:200]))
        time.sleep(1.2)
        if _volume_matches(n, part_no, want_fs="exfat", want_label=DATA_LABEL):
            job.log("数据分区已格式化为 exFAT（卷标 %s），占满剩余空间" % DATA_LABEL)
            return
        _diskpart([f"select disk {n}", "rescan"], timeout=90)
        time.sleep(1.8)
        if _volume_matches(n, part_no, want_fs="exfat", want_label=DATA_LABEL):
            return
    raise RuntimeError("数据分区格式化失败（系统区已写入成功）：%s" % last_out)


def extend_data_partition(n: int, part_no: int, job):
    """Grow exFAT filesystem into the enlarged data partition (full clone)."""
    for attempt in range(3):
        out = _diskpart([
            f"select disk {n}",
            f"select partition {part_no}",
            "extend",
        ], timeout=240)
        text = _clean_dp_output(out)
        job.log("扩展数据分区文件系统：%s" % text.replace("\n", " ")[:200])
        time.sleep(1.2)
        if not _dp_has_error(out):
            # double-check with PowerShell Resize-Partition if volume still smaller
            if _volume_fills_partition(n, part_no, job):
                return
        _diskpart([f"select disk {n}", "rescan"], timeout=90)
        time.sleep(1.5)
    if not _volume_fills_partition(n, part_no, job):
        try:
            run_powershell(
                "$ErrorActionPreference='SilentlyContinue';"
                f"$p=Get-Partition -DiskNumber {n} -PartitionNumber {part_no};"
                f"Resize-Partition -DiskNumber {n} -PartitionNumber {part_no} -Size $p.Size",
                timeout=240,
            )
        except Exception:
            pass
        time.sleep(1.0)
        if not _volume_fills_partition(n, part_no, job):
            job.log("警告：分区表已扩展到整卡，但文件系统扩展未确认成功，可在 Windows 磁盘管理中检查")


def _volume_fills_partition(n: int, part_no: int, job=None) -> bool:
    try:
        d = find_disk_info(list_disks(), n)
    except Exception:
        return False
    for p in d["partitions"]:
        if int(p["number"]) == int(part_no):
            if p["size"] > 0 and p["fs"]:
                return True
    return False


# --------------------------------------------------------------------------
# Image header helpers
# --------------------------------------------------------------------------

HEADER_STRUCT = struct.Struct("<8sIIIIQQQ32sQ64s")
HEADER_EXT = struct.Struct("<QQ32s")   # archive_offset, archive_size, archive_sha256
ARCHIVE_MAGIC = b"BNARCH1\x00"


def pack_image_header(mode: int, source_total: int, payload_sectors: int,
                      sha_digest: bytes, data_first_lba: int, model: str,
                      archive_offset: int = 0, archive_size: int = 0,
                      archive_sha: bytes = b"") -> bytes:
    buf = bytearray(HEADER_SIZE)
    HEADER_STRUCT.pack_into(
        buf, 0, MAGIC, IMAGE_VERSION, mode, SECTOR, HEADER_SIZE,
        int(time.time()), source_total, payload_sectors,
        sha_digest, data_first_lba, model.encode("utf-8", "replace")[:64],
    )
    if len(archive_sha) != 32:
        archive_sha = b"\x00" * 32
    HEADER_EXT.pack_into(buf, 160, archive_offset, archive_size, archive_sha)
    return bytes(buf)


def _bnimg_info_from_head(head: bytes, fsize):
    """Parse a BananaMaker (.bnimg) header; fsize=None skips the size check."""
    if len(head) < HEADER_SIZE:
        raise RuntimeError("不是有效的 BananaMaker 刷机包（文件过小）")
    (magic, ver, mode, ss, hsz, created, source_total, payload_sectors,
     sha, data_first, model) = HEADER_STRUCT.unpack_from(head, 0)
    if magic != MAGIC:
        raise RuntimeError("不是 BananaMaker 刷机包文件（扩展名 .bnimg / .bnimg.gz）")
    if ver not in (1, 2):
        raise RuntimeError("不支持的刷机包版本：%d" % ver)
    if ss != SECTOR or mode not in (MODE_SYSTEM, MODE_FULL, MODE_COMPACT):
        raise RuntimeError("刷机包头信息无效")
    archive_offset = archive_size = 0
    archive_sha = b"\x00" * 32
    if ver >= 2:
        archive_offset, archive_size, archive_sha = HEADER_EXT.unpack_from(head, 160)
    payload_bytes = payload_sectors * SECTOR
    need = HEADER_SIZE + payload_bytes
    if mode == MODE_COMPACT:
        if ver < 2 or archive_offset < need:
            raise RuntimeError("精简刷机包头信息无效")
        need = archive_offset + archive_size
    if fsize is not None and fsize < need:
        raise RuntimeError("刷机包文件不完整（应为 %.1f MB）" % (need / 1048576.0))
    names = {MODE_COMPACT: "精简刷机包", MODE_SYSTEM: "系统刷机包（旧格式）", MODE_FULL: "完整刷机包"}
    return {
        "mode": mode,
        "mode_name": names[mode],
        "version": ver,
        "source_total": source_total,
        "payload_sectors": payload_sectors,
        "payload_bytes": payload_bytes,
        "sha256": sha.hex(),
        "data_first_lba": data_first,
        "model": model.decode("utf-8", "replace").split("\x00")[0],
        "created": created,
        "size_bytes": fsize if fsize is not None else 0,
        "archive_offset": archive_offset,
        "archive_size": archive_size,
        "archive_sha256": archive_sha.hex(),
    }


def read_image_header(path: str) -> dict:
    if not os.path.isfile(path):
        raise RuntimeError("刷机包文件不存在：%s" % path)
    fsize = os.path.getsize(path)
    if fsize < HEADER_SIZE:
        raise RuntimeError("不是有效的 BananaMaker 刷机包（文件过小）")
    with open(path, "rb") as f:
        head = f.read(HEADER_SIZE)
    return _bnimg_info_from_head(head, fsize)


# --------------------------------------------------------------------------
# Raw system-region images (.img / .img.gz) and gzip-wrapped packages
# --------------------------------------------------------------------------

RAW_IMG_MIN_SECTORS = 20000
GZIP_MAGIC = b"\x1f\x8b"
RAW_HEAD_BYTES = 16384 * SECTOR + 4     # enough for GPT + idbloader + u-boot FIT


def _reader_from_bytes(data: bytes):
    n = len(data)

    def reader(off, size):
        if off < 0 or size < 0 or off + size > n:
            raise RuntimeError("镜像文件不完整（需要 %.1f MB，实际只有 %.1f MB）" % (
                (off + size) / 1048576.0, n / 1048576.0))
        return data[off:off + size]
    return reader


def _inspect_raw_reader(reader, size: int) -> dict:
    """Validate a BananaOS raw system-region image from a random-access reader.

    Such an image covers the system region only (GPT + idbloader + u-boot +
    boot + banana-root-a/b); banana-data is created on the target card.
    """
    if size < RAW_IMG_MIN_SECTORS * SECTOR:
        raise RuntimeError("不是有效的系统区镜像（文件只有 %.1f MB，至少需要 %.1f MB）" % (
            size / 1048576.0, RAW_IMG_MIN_SECTORS * SECTOR / 1048576.0))
    gpt = parse_gpt_reader(reader)
    names = [p["name"] for p in gpt["parts"]]
    low = {n.lower() for n in names}
    roots = [n for n in low if n.startswith("banana-root")]
    if "boot" not in low or not roots:
        raise RuntimeError("这不是 BananaOS 系统区镜像（缺少 boot / banana-root 分区，现有分区：%s）" % (
            "、".join(names) or "无"))
    id_ok = reader(64 * SECTOR, 4) == b"RKNS"
    fit_ok = reader(16384 * SECTOR, 4) == b"\xd0\x0d\xfe\xed"
    if not id_ok or not fit_ok:
        raise RuntimeError("镜像中未找到完整引导程序（idbloader：%s，u-boot FIT：%s）" % (
            "存在" if id_ok else "缺失", "存在" if fit_ok else "缺失"))
    data_parts = [p for p in gpt["parts"] if p["name"].lower() == DATA_PART_NAME]
    if data_parts:
        data_first = data_parts[0]["first_lba"]
    else:
        data_first = max(p["last_lba"] for p in gpt["parts"]) + 1
    if data_first * SECTOR > size:
        raise RuntimeError("镜像文件不完整：系统区需要 %.1f MB，镜像只有 %.1f MB" % (
            data_first * SECTOR / 1048576.0, size / 1048576.0))
    parts = [{
        "number": p["number"],
        "name": p["name"],
        "first_lba": p["first_lba"],
        "last_lba": p["last_lba"],
        "size_mb": round((p["last_lba"] - p["first_lba"] + 1) * SECTOR / 1048576.0, 1),
    } for p in gpt["parts"]]
    return {
        "gpt": gpt,
        "partitions": parts,
        "total_sectors": size // SECTOR,
        "size": size,
        "data_first_lba": data_first,
        "payload_sectors": data_first,
        "payload_bytes": data_first * SECTOR,
        "has_bootloader": True,
    }


def inspect_raw_image(path: str) -> dict:
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise RuntimeError("原始镜像文件不存在：%s" % path)
    fsize = os.path.getsize(path)

    def reader(off, size):
        if off < 0 or size < 0 or off + size > fsize:
            raise RuntimeError("镜像文件不完整（需要 %.1f MB，文件只有 %.1f MB）" % (
                (off + size) / 1048576.0, fsize / 1048576.0))
        with open(path, "rb") as f:
            f.seek(off)
            b = f.read(size)
        if len(b) != size:
            raise RuntimeError("读取镜像文件失败")
        return b

    info = _inspect_raw_reader(reader, fsize)
    info["path"] = path
    return info


def _gzip_uncompressed_size(path: str):
    """Uncompressed size from the gzip trailer (ISIZE, low 32 bits); None if unknown."""
    try:
        with open(path, "rb") as f:
            f.seek(-4, os.SEEK_END)
            tail = f.read(4)
        if len(tail) != 4:
            return None
        return struct.unpack("<I", tail)[0]
    except OSError:
        return None


def _gzip_head(path: str, n: int) -> bytes:
    try:
        with gzip.open(path, "rb") as g:
            return g.read(n)
    except (OSError, EOFError, zlib.error) as e:
        raise RuntimeError("不是有效的 gzip 压缩包：%s" % e)


def _raw_package_info(raw: dict, st: os.stat_result, gz: bool, inner_size: int) -> dict:
    return {
        "kind": "raw",
        "format": "raw",
        "gzip": gz,
        "mode": 0,
        "mode_name": "系统区镜像（.img.gz）" if gz else "系统区镜像（.img）",
        "version": 0,
        "source_total": raw["total_sectors"],
        "payload_sectors": raw["payload_sectors"],
        "payload_bytes": raw["payload_bytes"],
        "sha256": "",
        "data_first_lba": raw["data_first_lba"],
        "model": "BananaOS 系统镜像",
        "created": int(st.st_mtime),
        "size_bytes": st.st_size,
        "archive_offset": 0,
        "archive_size": 0,
        "archive_sha256": "",
        "partitions": raw["partitions"],
        "inner_size_bytes": inner_size,
    }


def read_package_info(path: str) -> dict:
    """Inspect any supported package: .bnimg, raw .img, or gzip-wrapped (.gz).

    Returns display-safe info (no raw GPT bytes).  For gzip packages the inner
    format is detected from the decompressed magic bytes.
    """
    path = os.path.abspath(path)
    if not os.path.isfile(path):
        raise RuntimeError("刷机包文件不存在：%s" % path)
    st = os.stat(path)
    fsize = st.st_size
    if fsize < 2:
        raise RuntimeError("不是有效的刷机包（文件过小）")
    with open(path, "rb") as f:
        magic2 = f.read(2)
    ext = os.path.splitext(path)[1].lower()
    if magic2 == GZIP_MAGIC:
        head = _gzip_head(path, RAW_HEAD_BYTES)
        if len(head) < 8:
            raise RuntimeError("gzip 压缩包内容为空或已损坏")
        isize = _gzip_uncompressed_size(path)
        inner_size = isize if isize and isize >= len(head) else len(head)
        if head[:8] == MAGIC:
            info = _bnimg_info_from_head(head, None)
            info["mode_name"] += "（gzip）"
            info["kind"] = "bnimg"
            info["format"] = "bnimg"
        else:
            raw = _inspect_raw_reader(_reader_from_bytes(head), inner_size)
            info = _raw_package_info(raw, st, True, inner_size)
        info["gzip"] = True
        info["size_bytes"] = fsize
        info["inner_size_bytes"] = inner_size
        info["created"] = int(st.st_mtime)
        return info
    with open(path, "rb") as f:
        magic8 = f.read(8)
    if magic8 == MAGIC or ext == ".bnimg":
        info = read_image_header(path)
        info["kind"] = "bnimg"
        info["format"] = "bnimg"
        info["gzip"] = False
        info["inner_size_bytes"] = fsize
        return info
    raw = inspect_raw_image(path)
    return _raw_package_info(raw, st, False, fsize)


# --------------------------------------------------------------------------
# Mounted volume helpers (data partition file copy / archive)
# --------------------------------------------------------------------------

def _lp(path: str) -> str:
    """Long-path friendly absolute path for Windows."""
    if path.startswith("\\\\?\\"):
        return path
    path = os.path.abspath(path)
    if len(path) >= 240:
        if path.startswith("\\\\"):
            return "\\\\?\\UNC\\" + path[2:]
        return "\\\\?\\" + path
    return path


def _find_part_letter(disk_no: int, part_no: int) -> str:
    try:
        d = find_disk_info(list_disks(), disk_no)
    except Exception:
        return ""
    for p in d["partitions"]:
        if int(p["number"]) == int(part_no):
            return p.get("letter") or ""
    return ""


def ensure_volume_letter(disk_no: int, part_no: int, job=None, wait: float = 25.0) -> str:
    t0 = time.time()
    while time.time() - t0 < wait:
        letter = _find_part_letter(disk_no, part_no)
        if letter and os.path.isdir(letter + ":\\"):
            return letter
        time.sleep(1.0)
    used = set()
    try:
        for d in list_disks():
            for p in d["partitions"]:
                if p.get("letter"):
                    used.add(p["letter"].upper())
    except Exception:
        pass
    free = None
    for ch in "ZYXWVUTSRQPONMLKJIHGFED":
        if ch not in used:
            free = ch
            break
    if not free:
        raise RuntimeError("没有可用的盘符可分配给磁盘 %d 的数据分区" % disk_no)
    out = _diskpart([f"select disk {disk_no}", f"select partition {part_no}",
                     f"assign letter={free}"], timeout=60)
    if job:
        job.log("为磁盘 %d 的数据分区分配盘符 %s:" % (disk_no, free))
    for _ in range(20):
        time.sleep(1.0)
        letter = _find_part_letter(disk_no, part_no)
        if letter and os.path.isdir(letter + ":\\"):
            return letter
    raise RuntimeError("无法访问磁盘 %d 的数据分区：%s" % (disk_no, _clean_dp_output(out)[-200:]))


def scan_data_volume(letter: str) -> dict:
    """Collect dirs and files of the data partition, skipping roms' files.

    All directories (including the full empty roms tree) are kept so the
    target gets the same folder structure but no game files.
    """
    root = letter.rstrip(":").upper() + ":\\"
    walk_root = "\\\\?\\" + root
    dirs = []
    files = []
    total = 0
    roms_files = 0
    roms_bytes = 0
    for dp, dn, fn in os.walk(walk_root):
        rel_dir = dp[len(walk_root):].strip("\\")
        if not rel_dir:
            dn[:] = [d for d in dn if d.lower() != "system volume information"]
        in_roms = (rel_dir.lower() == "roms" or rel_dir.lower().startswith("roms\\"))
        for d in dn:
            dirs.append((rel_dir + "\\" + d) if rel_dir else d)
        if in_roms:
            for f in fn:
                try:
                    roms_bytes += os.path.getsize(os.path.join(dp, f))
                except OSError:
                    pass
                roms_files += 1
            continue
        for f in fn:
            full = os.path.join(dp, f)
            try:
                st = os.stat(full)
            except OSError:
                continue
            rel = (rel_dir + "\\" + f) if rel_dir else f
            files.append((rel, st.st_size, st.st_mtime_ns))
            total += st.st_size
    if not any(d.lower() == "roms" for d in dirs):
        dirs.append("roms")
    dirs.sort(key=str.lower)
    files.sort(key=lambda x: x[0].lower())
    return {
        "dirs": dirs, "files": files, "total_bytes": total,
        "roms_files": roms_files, "roms_bytes": roms_bytes,
    }


def copy_volume_filtered(job: "Job", src_letter: str, dst_letter: str, pct0: float, pct1: float) -> dict:
    scan = scan_data_volume(src_letter)
    job.log("数据分区：复制 %d 个文件 / %.1f MB；跳过 roms 中 %d 个文件（%.2f GB），保留空的 roms 目录结构" % (
        len(scan["files"]), scan["total_bytes"] / 1048576.0,
        scan["roms_files"], scan["roms_bytes"] / 1073741824.0))
    src_root = src_letter.rstrip(":").upper() + ":\\"
    dst_root = dst_letter.rstrip(":").upper() + ":\\"
    for rel in scan["dirs"]:
        os.makedirs(_lp(os.path.join(dst_root, rel)), exist_ok=True)
    total = scan["total_bytes"]
    done = 0
    t0 = time.time()
    last = 0.0
    files = scan["files"]
    for idx, (rel, size, mtime_ns) in enumerate(files):
        if job.cancel_event.is_set():
            raise Cancelled()
        srcp = _lp(os.path.join(src_root, rel))
        dstp = _lp(os.path.join(dst_root, rel))
        try:
            with open(srcp, "rb") as fi, open(dstp, "wb") as fo:
                shutil.copyfileobj(fi, fo, 1024 * 1024)
            try:
                os.utime(dstp, ns=(mtime_ns, mtime_ns))
            except OSError:
                pass
        except OSError as e:
            raise RuntimeError("复制数据文件失败：%s（%s）" % (rel, e))
        done += size
        now = time.time()
        if now - last >= 0.1 or idx == len(files) - 1:
            el = max(now - t0, 0.001)
            speed = done / el
            eta = (total - done) / speed if speed > 0 else 0
            pct = pct1 if total <= 0 else pct0 + (pct1 - pct0) * done / total
            job.progress(pct=pct, done=done, total=total, speed=speed, eta=eta)
            last = now
    if total <= 0:
        job.progress(pct=pct1, done=0, total=0)
    return scan


def write_archive(job: "Job", src_letter: str, f, pct0: float, pct1: float):
    """Write compact data archive (dirs + files except roms files) to f."""
    scan = scan_data_volume(src_letter)
    job.log("数据分区归档：%d 个文件 / %.1f MB；跳过 roms 中 %d 个文件（%.2f GB），保留空的 roms 目录结构" % (
        len(scan["files"]), scan["total_bytes"] / 1048576.0,
        scan["roms_files"], scan["roms_bytes"] / 1073741824.0))
    sha = hashlib.sha256()
    written = [0]

    def emit(b):
        f.write(b)
        sha.update(b)
        written[0] += len(b)

    dirs = scan["dirs"]
    files = scan["files"]
    emit(struct.pack("<8sQ", ARCHIVE_MAGIC, len(dirs) + len(files)))
    est = scan["total_bytes"] + (len(dirs) + len(files)) * 24
    for rel in dirs:
        est += len(rel.encode("utf-8"))
    for rel, _, _ in files:
        est += len(rel.encode("utf-8"))
    est = max(est, 1)
    done = written[0]
    t0 = time.time()
    last = 0.0

    def report(force=False):
        nonlocal last
        now = time.time()
        if force or now - last >= 0.1:
            el = max(now - t0, 0.001)
            speed = done / el
            pct = pct0 + (pct1 - pct0) * min(1.0, done / est)
            job.progress(pct=pct, done=done, total=est, speed=speed,
                         eta=(est - done) / speed if speed > 0 else 0)
            last = now

    for rel in dirs:
        if job.cancel_event.is_set():
            raise Cancelled()
        pb = rel.replace("\\", "/").encode("utf-8")
        if len(pb) > 65535:
            raise RuntimeError("路径过长：%s" % rel)
        emit(struct.pack("<HBIqQ", len(pb), 0, 0, 0, 0) + pb)
        done += 20 + len(pb)
        report()

    src_root = src_letter.rstrip(":").upper() + ":\\"
    for idx, (rel, size, mtime_ns) in enumerate(files):
        if job.cancel_event.is_set():
            raise Cancelled()
        pb = rel.replace("\\", "/").encode("utf-8")
        if len(pb) > 65535:
            raise RuntimeError("路径过长：%s" % rel)
        emit(struct.pack("<HBIqQ", len(pb), 1, 0, mtime_ns, size) + pb)
        done += 20 + len(pb)
        srcp = _lp(os.path.join(src_root, rel))
        try:
            with open(srcp, "rb") as fi:
                remaining = size
                while remaining > 0:
                    if job.cancel_event.is_set():
                        raise Cancelled()
                    b = fi.read(min(1024 * 1024, remaining))
                    if not b:
                        raise IOError("文件内容被截断")
                    emit(b)
                    remaining -= len(b)
                    done += len(b)
                    report()
        except OSError as e:
            raise RuntimeError("读取数据文件失败：%s（%s）" % (rel, e))
        report(idx == len(files) - 1)
    job.progress(pct=pct1, done=est, total=est)
    return sha.digest(), written[0], scan


def extract_archive(job: "Job", img_path: str, archive_offset: int, archive_size: int,
                    dst_letter: str, pct0: float, pct1: float):
    dst_root = dst_letter.rstrip(":").upper() + ":\\"
    pos = [0]
    t0 = time.time()
    last = [0.0]

    def read_stream(f, n):
        out = bytearray()
        while len(out) < n:
            if job.cancel_event.is_set():
                raise Cancelled()
            b = f.read(min(1024 * 1024, n - len(out)))
            if not b:
                raise RuntimeError("刷机包中的归档数据不完整")
            out += b
        pos[0] += n
        return bytes(out)

    def report(force=False):
        now = time.time()
        if force or now - last[0] >= 0.1:
            frac = pos[0] / archive_size if archive_size else 1.0
            el = max(now - t0, 0.001)
            speed = pos[0] / el
            job.progress(pct=pct0 + (pct1 - pct0) * min(1.0, max(0.0, frac)),
                         done=pos[0], total=archive_size, speed=speed,
                         eta=max(0.0, (archive_size - pos[0]) / speed) if speed > 0 else 0)
            last[0] = now

    n_dirs = n_files = 0
    job.progress(phase="正在向数据分区恢复文件（跳过 roms 游戏，保留空目录）", pct=pct0)
    with open(img_path, "rb", buffering=0) as f:
        f.seek(archive_offset)
        head = read_stream(f, 16)
        magic, count = struct.unpack("<8sQ", head)
        if magic != ARCHIVE_MAGIC:
            raise RuntimeError("精简刷机包的数据归档已损坏（标识无效）")
        for _ in range(count):
            hdr = read_stream(f, 23)
            plen, kind, _res, mtime_ns, size = struct.unpack("<HBIqQ", hdr)
            if plen <= 0 or plen > 32768:
                raise RuntimeError("刷机包归档中的路径无效")
            try:
                rel = read_stream(f, plen).decode("utf-8")
            except UnicodeDecodeError:
                raise RuntimeError("刷机包归档中的文件名编码无效")
            rel_os = rel.replace("/", "\\")
            if (rel_os.startswith("\\") or ":" in rel_os
                    or any(part == ".." for part in rel_os.split("\\"))):
                raise RuntimeError("刷机包归档包含非法路径：%s" % rel)
            target = os.path.join(dst_root, rel_os)
            if kind == 0:
                os.makedirs(_lp(target), exist_ok=True)
                n_dirs += 1
            elif kind == 1:
                parent = os.path.dirname(target)
                if parent:
                    os.makedirs(_lp(parent), exist_ok=True)
                tp = _lp(target)
                with open(tp, "wb") as fo:
                    remaining = size
                    while remaining > 0:
                        b = read_stream(f, min(1024 * 1024, remaining))
                        fo.write(b)
                        remaining -= len(b)
                        report()
                try:
                    os.utime(tp, ns=(mtime_ns, mtime_ns))
                except OSError:
                    pass
                n_files += 1
            else:
                raise RuntimeError("刷机包归档条目类型无效")
            report(True)
    if pos[0] != archive_size:
        raise RuntimeError("刷机包归档长度与刷机包头不一致")
    job.progress(pct=pct1, done=archive_size, total=archive_size)
    job.log("数据分区恢复完成：%d 个文件、%d 个目录（roms 保持为空目录）" % (n_files, n_dirs))
    return n_files, n_dirs


GPT_PRIMARY_AREA_END = 34 * SECTOR   # MBR + primary GPT header + 128x128 entry array
# Bytes of the first 16 MB that are not compared byte-for-byte for raw images:
#   440..444        MBR disk signature (Windows assigns its own on the target)
#   LBA 1..33       primary GPT header + entries (zeroed during the copy and
#                   replaced by the adapted GPT afterwards)
VERIFY_SKIP_RANGES = ((440, 444), (SECTOR, GPT_PRIMARY_AREA_END))


def _mask_primary_gpt(dst_offset: int, data: bytes) -> bytes:
    """Zero the primary GPT area inside a raw payload chunk.

    Windows enumerates and mounts partitions as soon as a valid GPT appears on
    the target disk, which can invalidate the raw disk handle while the card
    is still being written.  The adapted GPT is written only after the whole
    payload has been transferred.
    """
    start = dst_offset
    end = dst_offset + len(data)
    lo = max(start, SECTOR)
    hi = min(end, GPT_PRIMARY_AREA_END)
    if lo >= hi:
        return data
    buf = bytearray(data)
    buf[lo - start:hi - start] = b"\x00" * (hi - lo)
    return bytes(buf)


def _filtered_region(data: bytes, length: int) -> bytes:
    out = bytearray()
    pos = 0
    for lo, hi in VERIFY_SKIP_RANGES:
        lo2, hi2 = max(0, min(lo, length)), max(0, min(hi, length))
        if lo2 > pos:
            out += data[pos:lo2]
        pos = max(pos, hi2)
    if pos < length:
        out += data[pos:length]
    return bytes(out)


def _original_offset(length: int, idx: int) -> int:
    pos = 0
    for lo, hi in VERIFY_SKIP_RANGES:
        lo2, hi2 = max(0, min(lo, length)), max(0, min(hi, length))
        if lo2 > pos:
            seg = lo2 - pos
            if idx < seg:
                return pos + idx
            idx -= seg
        pos = max(pos, hi2)
    return pos + idx


def verify_region_bytes(job: "Job", a: bytes, dst_fd: int, what: str = "引导区",
                        skip_gpt: bool = False):
    b = read_exact_at(dst_fd, 0, len(a))
    if skip_gpt:
        ea = _filtered_region(a, len(a))
        eb = _filtered_region(b, len(a))
        if ea != eb:
            i = next(i for i in range(len(ea)) if ea[i] != eb[i])
            diff = _original_offset(len(a), i)
            raise RuntimeError("%s校验失败：目标卡与源数据不一致（首个差异偏移 0x%x）" % (what, diff))
    elif a != b:
        diff = next(i for i in range(len(a)) if a[i] != b[i])
        raise RuntimeError("%s校验失败：目标卡与源数据不一致（首个差异偏移 0x%x）" % (what, diff))
    if len(a) >= 16384 * SECTOR + 4 and a[16384 * SECTOR:16384 * SECTOR + 4] == b"\xd0\x0d\xfe\xed":
        job.log("%s前 %.0f MB 已逐字节校验一致（含 idbloader 与 u-boot FIT%s）" % (
            what, len(a) / 1048576.0, "；GPT 主表区将在随后重建" if skip_gpt else ""))
    else:
        job.log("%s前 %.0f MB 已逐字节校验一致" % (what, len(a) / 1048576.0))


# --------------------------------------------------------------------------
# Job engine
# --------------------------------------------------------------------------

class Job:
    def __init__(self, kind: str, title: str, meta=None):
        self.kind = kind
        self.title = title
        self.meta = meta or {}
        self.state = "running"          # running / done / error / cancelled
        self.phase = "准备中"
        self.percent = 0.0
        self.done = 0
        self.total = 0
        self.speed = 0.0
        self.eta = None
        self.logs = []
        self.error = None
        self.result = None
        self.cancel_event = threading.Event()
        self.lock = threading.Lock()
        self.started = time.time()
        self.finished = None
        self.pct_map = None             # optional (lo, hi) remap for nested phases

    def log(self, msg: str):
        line = "[%s] %s" % (time.strftime("%H:%M:%S"), msg)
        with self.lock:
            self.logs.append(line)
            if len(self.logs) > 600:
                del self.logs[:100]
        try:
            print(line, flush=True)
        except Exception:
            pass

    def progress(self, phase=None, pct=None, done=None, total=None, speed=None, eta=None):
        with self.lock:
            if phase is not None:
                self.phase = phase
            if pct is not None:
                v = float(pct)
                if self.pct_map is not None:
                    lo, hi = self.pct_map
                    v = lo + (hi - lo) * v / 100.0
                self.percent = max(0.0, min(100.0, v))
            if done is not None:
                self.done = int(done)
            if total is not None:
                self.total = int(total)
            if speed is not None:
                self.speed = float(speed)
            if eta is not None:
                self.eta = float(eta)

    def snapshot(self, lang: str = "zh") -> dict:
        with self.lock:
            return {
                "kind": self.kind,
                "title": _tr(self.title, lang),
                "state": self.state,
                "phase": _tr(self.phase, lang),
                "percent": round(self.percent, 2),
                "done": self.done,
                "total": self.total,
                "speed": round(self.speed, 1),
                "eta": None if self.eta is None else round(self.eta, 1),
                "logs": [_tr_log(line, lang) for line in self.logs],
                "error": _tr(self.error, lang),
                "result": self.result,
                "meta": self.meta,
                "elapsed": round((self.finished or time.time()) - self.started, 1),
            }


JOB = None
JOB_LOCK = threading.Lock()


def copy_with_progress(src_fd, dst_fd, total_bytes, job, pct0, pct1,
                       digest=None, src_offset=0, dst_offset=0,
                       src_label="源设备", dst_label="目标设备",
                       src_disk=None, dst_disk=None):
    """Copy raw bytes; returns (src_fd, dst_fd) which may be freshly reopened handles."""
    done = 0
    t0 = time.time()
    last = 0.0
    while done < total_bytes:
        if job.cancel_event.is_set():
            raise Cancelled()
        n = min(CHUNK, total_bytes - done)
        try:
            data, src_fd = _io_with_retry(
                job, src_fd, src_disk, False, "读取%s" % src_label,
                lambda f: read_exact_at(f, src_offset + done, n))
        except OSError as e:
            raise RuntimeError(
                "读取%s 失败（偏移 %.3f GB，已复制 %.2f / %.2f GB）：%s\n"
                "可能原因：源卡读取错误、坏道或读卡器松动/被拔出。请重新插好读卡器或更换源卡后重试。"
                % (src_label, (src_offset + done) / 1073741824.0, done / 1073741824.0,
                   total_bytes / 1073741824.0, _io_err(e)))
        if digest is not None:
            digest.update(data)
        try:
            _, dst_fd = _io_with_retry(
                job, dst_fd, dst_disk, True, "写入%s" % dst_label,
                lambda f: write_exact_at(f, dst_offset + done, data))
        except OSError as e:
            raise RuntimeError(
                "写入%s 失败（偏移 %.3f GB，已写入 %.2f / %.2f GB）：%s\n"
                "可能原因：目标卡实际容量小于标称值（虚标/扩容卡）、卡已损坏，或读卡器/USB 松动。"
                "请更换目标卡或读卡器后重试。"
                % (dst_label, (dst_offset + done) / 1073741824.0, done / 1073741824.0,
                   total_bytes / 1073741824.0, _io_err(e)))
        done += n
        now = time.time()
        if now - last >= 0.12 or done == total_bytes:
            el = max(now - t0, 1e-6)
            speed = done / el
            eta = (total_bytes - done) / speed if speed > 0 else 0
            job.progress(pct=pct0 + (pct1 - pct0) * done / total_bytes,
                         done=done, total=total_bytes, speed=speed, eta=eta)
            last = now
    return src_fd, dst_fd


def _validate_disks(src_n, dst_n, disks):
    src = find_disk_info(disks, src_n)
    dst = find_disk_info(disks, dst_n)
    if int(src["number"]) == int(dst["number"]):
        raise RuntimeError("源卡和目标卡不能是同一张卡")
    if src["system"] or src["boot"]:
        raise RuntimeError("不能选择系统盘作为源卡")
    if dst["system"] or dst["boot"]:
        raise RuntimeError("不能选择系统盘作为目标卡")
    if not src.get("removable"):
        raise RuntimeError("源卡必须是 USB/SD 读卡器中的外置存储卡（不支持内置磁盘）")
    if not dst.get("removable"):
        raise RuntimeError("目标卡必须是 USB/SD 读卡器中的外置存储卡（不支持内置磁盘）")
    return src, dst


# --------------------------------------------------------------------------
# Operations
# --------------------------------------------------------------------------

def op_card2card(job: Job, src: dict, dst: dict, mode: str):
    if not is_admin():
        raise RuntimeError("需要管理员权限")
    if mode == "system":
        mode = "compact"
    if mode not in ("compact", "full"):
        raise RuntimeError("未知克隆模式")
    src_n, dst_n = src["number"], dst["number"]
    src_total = src["size"] // SECTOR
    dst_total = dst["size"] // SECTOR
    compact = (mode == "compact")

    job.progress(phase="读取源卡分区表", pct=1)
    src_fd = open_disk(src_n, write=False)
    try:
        gpt = parse_gpt_disk(src_fd)
        data_idx = find_part(gpt, DATA_PART_NAME)
        src_letter = ""
        if compact:
            if data_idx is None:
                raise RuntimeError("源卡 GPT 中没有 %s 分区，无法精简克隆；请改用完整克隆" % DATA_PART_NAME)
            data_part = gpt["parts"][data_idx]
            payload_sectors = data_part["first_lba"]
            if payload_sectors <= 0:
                raise RuntimeError("源卡分区表异常：数据分区起始扇区无效")
            ent_sectors = gpt_entries_sectors(gpt)
            last_usable = dst_total - 2 - ent_sectors
            if last_usable < data_part["first_lba"] + 2048:
                raise RuntimeError("目标卡容量太小，连系统区都放不下")
            job.log("精简克隆：复制引导+系统区 %.1f MB，以及数据分区内容（设置/存档/应用等）；跳过 roms 里的游戏文件，但保留全部空目录" % (
                payload_sectors * SECTOR / 1048576.0))
            src_letter = ensure_volume_letter(src_n, data_part["number"], job)
        else:
            if dst_total < src_total:
                raise RuntimeError(
                    "完整克隆要求目标卡容量 ≥ 源卡（目标 %.2f GB < 源 %.2f GB），请改用精简克隆" % (
                        dst["size"] / 1073741824.0, src["size"] / 1073741824.0))
            payload_sectors = src_total
            job.log("完整克隆：复制整卡 %.2f GB（含 roms 游戏）" % (src["size"] / 1073741824.0))
            real_src = disk_length_bytes(src_fd)
            real_dst = _raw_capacity(dst_n)
            if real_src and real_dst:
                job.log("设备实际容量：源卡 %.2f GB，目标卡 %.2f GB" % (
                    real_src / 1073741824.0, real_dst / 1073741824.0))
            if real_src and real_src < payload_sectors * SECTOR:
                raise RuntimeError(
                    "源卡实际可读容量 %.2f GB 小于系统报告的 %.2f GB，无法完整读取，请更换源卡或读卡器" % (
                        real_src / 1073741824.0, payload_sectors * SECTOR / 1073741824.0))
            if real_dst and real_dst < payload_sectors * SECTOR:
                raise RuntimeError(
                    "目标卡实际容量 %.2f GB 小于源卡 %.2f GB，无法完整克隆，请更换容量足够的正品卡" % (
                        real_dst / 1073741824.0, src["size"] / 1073741824.0))

        job.progress(phase="清理目标卡分区表", pct=2)
        wipe_target(dst_n, job)

        dst_fd = open_disk(dst_n, write=True)
        try:
            job.progress(phase="正在写入引导程序与系统区", pct=3)
            src_fd, dst_fd = copy_with_progress(
                src_fd, dst_fd, payload_sectors * SECTOR, job, 3, 38 if compact else 93,
                src_label="源卡 %d" % src_n, dst_label="目标卡 %d" % dst_n,
                src_disk=src_n, dst_disk=dst_n)
            if job.cancel_event.is_set():
                raise Cancelled()
            job.progress(phase="校验引导程序", pct=39 if compact else 94)
            boot_len = min(payload_sectors, 32768) * SECTOR
            verify_region_bytes(job, read_exact_at(src_fd, 0, boot_len), dst_fd, "引导区")
            job.progress(phase="修正分区表（适配目标卡容量）", pct=40 if compact else 95)
            adapted = adapt_gpt(gpt, dst_total, uuid.uuid4().bytes_le,
                                extend_data=True, data_idx=data_idx, log_fn=job.log)
            write_adapted_gpt(dst_fd, adapted)
            os.close(dst_fd)
            dst_fd = None
        finally:
            if dst_fd is not None:
                os.close(dst_fd)
    finally:
        os.close(src_fd)

    job.progress(phase="刷新分区表", pct=41 if compact else 97)
    rescan_disk(dst_n, job)
    if compact:
        job.progress(phase="格式化空数据分区（exFAT）", pct=43)
        format_data_partition(dst_n, data_part["number"], job)
        src_letter = ensure_volume_letter(src_n, data_part["number"], job)
        dst_letter = ensure_volume_letter(dst_n, data_part["number"], job)
        job.log("开始复制数据分区内容（源 %s: → 目标 %s:）" % (src_letter, dst_letter))
        job.progress(phase="复制数据分区内容（跳过 roms 游戏，保留空目录）", pct=45)
        scan = copy_volume_filtered(job, src_letter, dst_letter, 45, 99)
        job.progress(phase="完成", pct=100)
        job.log("精简克隆完成：复制 %d 个文件（%.1f MB），roms 只保留空目录，数据分区已占满目标卡剩余容量" % (
            len(scan["files"]), scan["total_bytes"] / 1048576.0))
    else:
        if data_idx is not None and dst_total > src_total:
            job.progress(phase="扩展数据分区文件系统", pct=98)
            extend_data_partition(dst_n, gpt["parts"][data_idx]["number"], job)
        time.sleep(1.0)
        job.progress(phase="完成", pct=100)
        job.log("完整克隆完成，数据分区已占满目标卡剩余容量")
    return {"mode": mode, "target_disk": dst_n}


def op_toimage(job: Job, src: dict, mode: str, out_path: str):
    if not is_admin():
        raise RuntimeError("需要管理员权限")
    if mode == "system":
        mode = "compact"
    if mode not in ("compact", "full"):
        raise RuntimeError("未知刷机包模式")
    compact = (mode == "compact")
    out_path = os.path.abspath(out_path)
    parent = os.path.dirname(out_path) or "."
    if not os.path.isdir(parent):
        raise RuntimeError("输出目录不存在：%s" % parent)
    if os.path.isdir(out_path):
        raise RuntimeError("输出路径是一个文件夹，请填写刷机包文件名")
    if not out_path.lower().endswith(".bnimg"):
        out_path += ".bnimg"
    src_n = src["number"]
    src_total = src["size"] // SECTOR

    job.progress(phase="读取源卡分区表", pct=1)
    src_fd = open_disk(src_n, write=False)
    try:
        gpt = parse_gpt_disk(src_fd)
        data_idx = find_part(gpt, DATA_PART_NAME)
        data_first = gpt["parts"][data_idx]["first_lba"] if data_idx is not None else 0
        src_letter = ""
        archive_est = 0
        if compact:
            if data_idx is None:
                raise RuntimeError("源卡 GPT 中没有 %s 分区，无法制作精简刷机包；请改用完整刷机包" % DATA_PART_NAME)
            payload_sectors = data_first
            src_letter = ensure_volume_letter(src_n, gpt["parts"][data_idx]["number"], job)
            preview = scan_data_volume(src_letter)
            archive_est = preview["total_bytes"] + 64 * 1024 * 1024
            job.log("精简刷机包：引导+系统区 %.1f MB + 数据分区内容 %.1f MB（%d 个文件）；跳过 roms 中 %.2f GB 游戏文件，保留空目录" % (
                payload_sectors * SECTOR / 1048576.0, preview["total_bytes"] / 1048576.0,
                len(preview["files"]), preview["roms_bytes"] / 1073741824.0))
        else:
            payload_sectors = src_total
            job.log("完整刷机包：整卡 %.2f GB（包含数据/游戏）" % (src["size"] / 1073741824.0))
        payload_bytes = payload_sectors * SECTOR
        free = shutil.disk_usage(parent).free
        if free < payload_bytes + archive_est + 32 * 1024 * 1024:
            raise RuntimeError("输出盘空间不足：需要 %.2f GB，可用 %.2f GB" % (
                (payload_bytes + archive_est) / 1073741824.0, free / 1073741824.0))

        tmp_path = out_path + ".part"
        job.log("输出文件：%s" % out_path)
        payload_digest = hashlib.sha256()
        try:
            with open(tmp_path, "wb", buffering=0) as f:
                f.write(bytes(HEADER_SIZE))
                done = 0
                t0 = time.time()
                last = 0.0
                job.progress(phase="正在写入系统与引导区", pct=2)
                while done < payload_bytes:
                    if job.cancel_event.is_set():
                        raise Cancelled()
                    n = min(CHUNK, payload_bytes - done)
                    try:
                        data, src_fd = _io_with_retry(
                            job, src_fd, src_n, False, "读取源卡 %d" % src_n,
                            lambda f: read_exact_at(f, done, n))
                    except OSError as e:
                        raise RuntimeError(
                            "读取源卡 %d 失败（偏移 %.3f GB，已读取 %.2f / %.2f GB）：%s\n"
                            "可能原因：源卡读取错误、坏道或读卡器松动/被拔出。"
                            % (src_n, done / 1073741824.0, done / 1073741824.0,
                               payload_bytes / 1073741824.0, _io_err(e)))
                    f.write(data)
                    payload_digest.update(data)
                    done += n
                    now = time.time()
                    if now - last >= 0.12 or done == payload_bytes:
                        el = max(now - t0, 1e-6)
                        speed = done / el
                        eta = (payload_bytes - done) / speed if speed > 0 else 0
                        pct_end = 45.0 if compact else 96.0
                        job.progress(pct=2 + (pct_end - 2) * done / payload_bytes,
                                     done=done, total=payload_bytes, speed=speed, eta=eta)
                        last = now
                archive_offset = archive_size = 0
                archive_sha = b"\x00" * 32
                if compact:
                    archive_offset = HEADER_SIZE + payload_bytes
                    job.progress(phase="正在归档数据分区内容", pct=46)
                    archive_sha, archive_size, scan = write_archive(job, src_letter, f, 46, 97)
                job.progress(phase="写入刷机包头与校验值", pct=98)
                header = pack_image_header(
                    MODE_COMPACT if compact else MODE_FULL, src_total, payload_sectors,
                    payload_digest.digest(), data_first, src["model"],
                    archive_offset, archive_size, archive_sha)
                f.seek(0)
                f.write(header)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_path, out_path)
        except Exception:
            try:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            except OSError:
                pass
            raise
    finally:
        os.close(src_fd)

    job.progress(phase="完成", pct=100)
    job.log("刷机包制作完成：%s（%.1f MB，SHA-256 %s…）" % (
        out_path, os.path.getsize(out_path) / 1048576.0, payload_digest.hexdigest()[:16]))
    return {"path": out_path, "size": os.path.getsize(out_path), "sha256": payload_digest.hexdigest()}


def _verify_file_section(job: Job, path: str, offset: int, size: int, pct0: float, pct1: float) -> str:
    h = hashlib.sha256()
    done = 0
    t0 = time.time()
    last = 0.0
    with open(path, "rb", buffering=0) as f:
        f.seek(offset)
        while done < size:
            if job.cancel_event.is_set():
                raise Cancelled()
            data = f.read(min(4 * 1024 * 1024, size - done))
            if not data:
                raise RuntimeError("刷机包文件不完整")
            h.update(data)
            done += len(data)
            now = time.time()
            if now - last >= 0.12 or done == size:
                speed = done / max(now - t0, 1e-6)
                job.progress(pct=pct0 + (pct1 - pct0) * done / size if size else pct1,
                             done=done, total=size, speed=speed,
                             eta=(size - done) / speed if speed > 0 else 0)
                last = now
    return h.hexdigest()


def _write_image_payload(job: Job, img_path: str, dst_fd: int, payload_bytes: int,
                         pct0: float, pct1: float, dst_label: str = "目标卡",
                         dst_disk=None, src_offset: int = HEADER_SIZE,
                         mask_gpt: bool = False):
    """Write the image payload to dst_fd; returns dst_fd (may be a freshly reopened handle)."""
    done = 0
    t0 = time.time()
    last = 0.0
    with open(img_path, "rb", buffering=0) as f:
        f.seek(src_offset)
        while done < payload_bytes:
            if job.cancel_event.is_set():
                raise Cancelled()
            n = min(CHUNK, payload_bytes - done)
            data = f.read(n)
            if len(data) < n:
                data += f.read(n - len(data))
            if len(data) != n:
                raise RuntimeError("读取刷机包文件失败（文件被截断？）")
            if mask_gpt:
                data = _mask_primary_gpt(done, data)
            try:
                _, dst_fd = _io_with_retry(
                    job, dst_fd, dst_disk, True, "写入%s" % dst_label,
                    lambda fd: write_exact_at(fd, done, data))
            except OSError as e:
                raise RuntimeError(
                    "写入%s 失败（偏移 %.3f GB，已写入 %.2f / %.2f GB）：%s\n"
                    "可能原因：目标卡实际容量小于标称值（虚标/扩容卡）、卡已损坏，或读卡器/USB 松动。"
                    "请更换目标卡或读卡器后重试。"
                    % (dst_label, done / 1073741824.0, done / 1073741824.0,
                       payload_bytes / 1073741824.0, _io_err(e)))
            done += n
            now = time.time()
            if now - last >= 0.12 or done == payload_bytes:
                el = max(now - t0, 1e-6)
                speed = done / el
                eta = (payload_bytes - done) / speed if speed > 0 else 0
                job.progress(pct=pct0 + (pct1 - pct0) * done / payload_bytes,
                             done=done, total=payload_bytes, speed=speed, eta=eta)
                last = now
    return dst_fd


def _image_payload_bytes_at(img_path: str, offset: int, length: int) -> bytes:
    with open(img_path, "rb") as f:
        f.seek(HEADER_SIZE + offset)
        return f.read(length)


def op_fromimage(job: Job, img_path: str, dst: dict):
    if not is_admin():
        raise RuntimeError("需要管理员权限")
    if not img_path:
        raise RuntimeError("请先选择刷机包文件")
    img_path = os.path.abspath(img_path)
    info = read_image_header(img_path)
    dst_n = dst["number"]
    dst_total = dst["size"] // SECTOR
    mode = info["mode"]
    compact = (mode == MODE_COMPACT)
    legacy_system = (mode == MODE_SYSTEM)
    need_fresh_data = compact or legacy_system
    payload_sectors = info["payload_sectors"]
    payload_bytes = info["payload_bytes"]
    archive_size = info["archive_size"]
    job.log("刷机包：%s，%s，源卡 %s，载荷 %.1f MB%s" % (
        os.path.basename(img_path), info["mode_name"], info["model"] or "未知",
        payload_bytes / 1048576.0,
        ("，数据归档 %.1f MB" % (archive_size / 1048576.0)) if compact else ""))

    # 1) verify checksums before touching the target card
    job.progress(phase="校验刷机包完整性", pct=0)
    if compact:
        payload_ok = _verify_file_section(job, img_path, HEADER_SIZE, payload_bytes, 0, 5)
        if payload_ok != info["sha256"]:
            raise RuntimeError("刷机包系统区 SHA-256 校验失败，文件可能已损坏，已中止（未改动目标卡）")
        data_ok = _verify_file_section(job, img_path, info["archive_offset"], archive_size, 5, 9)
        if data_ok != info["archive_sha256"]:
            raise RuntimeError("刷机包数据归档 SHA-256 校验失败，文件可能已损坏，已中止（未改动目标卡）")
    else:
        payload_ok = _verify_file_section(job, img_path, HEADER_SIZE, payload_bytes, 0, 9)
        if payload_ok != info["sha256"]:
            raise RuntimeError("刷机包 SHA-256 校验失败，文件可能已损坏，已中止（未改动目标卡）")
    job.log("刷机包校验通过")

    # 2) read the source GPT from the image payload and validate target size
    def img_reader(off, size):
        return _image_payload_bytes_at(img_path, off, size)

    gpt = parse_gpt_reader(img_reader)
    data_idx = find_part(gpt, DATA_PART_NAME)
    ent_sectors = gpt_entries_sectors(gpt)
    last_usable = dst_total - 2 - ent_sectors
    if need_fresh_data:
        if data_idx is None:
            raise RuntimeError("刷机包中没有 %s 分区，无法恢复为可启动系统" % DATA_PART_NAME)
        data_first = gpt["parts"][data_idx]["first_lba"]
        if last_usable < data_first + 2048:
            raise RuntimeError("目标卡容量太小，放不下刷机包中的系统区")
    else:
        if dst_total < info["source_total"]:
            raise RuntimeError(
                "完整刷机包恢复到目标卡要求容量 ≥ 源卡（目标 %.2f GB < 源 %.2f GB）" % (
                    dst["size"] / 1073741824.0, info["source_total"] * SECTOR / 1073741824.0))
        if data_idx is not None and last_usable < gpt["parts"][data_idx]["last_lba"]:
            raise RuntimeError("目标卡容量不足以容纳刷机包中的数据分区")
        real_dst = _raw_capacity(dst_n)
        if real_dst:
            job.log("目标卡实际容量 %.2f GB" % (real_dst / 1073741824.0))
        if real_dst and real_dst < payload_bytes:
            raise RuntimeError(
                "目标卡实际容量 %.2f GB 小于刷机包载荷 %.2f GB，无法完整写入，请更换容量足够的正品卡" % (
                    real_dst / 1073741824.0, payload_bytes / 1073741824.0))

    # 3) wipe + write payload + verify bootloader + adapt GPT
    job.progress(phase="清理目标卡分区表", pct=10)
    wipe_target(dst_n, job)
    dst_fd = open_disk(dst_n, write=True)
    try:
        job.progress(phase="正在写入刷机包到目标卡", pct=11)
        dst_fd = _write_image_payload(job, img_path, dst_fd, payload_bytes, 11, 40 if compact else 94,
                                      dst_label="目标卡 %d" % dst_n, dst_disk=dst_n)
        if job.cancel_event.is_set():
            raise Cancelled()
        job.progress(phase="校验引导程序", pct=40.5 if compact else 94.5)
        boot_len = min(payload_sectors, 32768) * SECTOR
        verify_region_bytes(job, _image_payload_bytes_at(img_path, 0, boot_len), dst_fd, "引导区")
        job.progress(phase="修正分区表（适配目标卡容量）", pct=41.5 if compact else 95)
        adapted = adapt_gpt(gpt, dst_total, uuid.uuid4().bytes_le,
                            extend_data=(need_fresh_data or data_idx is not None),
                            data_idx=data_idx, log_fn=job.log)
        write_adapted_gpt(dst_fd, adapted)
        os.close(dst_fd)
        dst_fd = None
    finally:
        if dst_fd is not None:
            os.close(dst_fd)

    job.progress(phase="刷新分区表", pct=42 if compact else 96)
    rescan_disk(dst_n, job)
    if need_fresh_data:
        job.progress(phase="格式化空数据分区（exFAT）", pct=43)
        format_data_partition(dst_n, gpt["parts"][data_idx]["number"], job)
        if compact:
            dst_letter = ensure_volume_letter(dst_n, gpt["parts"][data_idx]["number"], job)
            job.progress(phase="正在向数据分区恢复文件（跳过 roms 游戏，保留空目录）", pct=44)
            extract_archive(job, img_path, info["archive_offset"], archive_size,
                            dst_letter, 44, 99)
        job.progress(phase="完成", pct=100)
        job.log("刷机包恢复完成：系统区已写入并通过引导校验，数据分区已占满目标卡剩余容量")
    else:
        if data_idx is not None and dst_total > info["source_total"]:
            job.progress(phase="扩展数据分区文件系统", pct=98)
            extend_data_partition(dst_n, gpt["parts"][data_idx]["number"], job)
        time.sleep(1.0)
        job.progress(phase="完成", pct=100)
        job.log("完整刷机包恢复完成，数据分区已占满目标卡剩余容量")
    return {"mode": info["mode_name"], "target_disk": dst_n}


def op_raw_image(job: Job, img_path: str, dst: dict, info: dict = None):
    """Flash a raw system-region image (.img): write system region, verify the
    boot area, rebuild GPT with a fresh banana-data partition filling the rest
    of the card, and format it exFAT."""
    if not is_admin():
        raise RuntimeError("需要管理员权限")
    if not img_path:
        raise RuntimeError("请先选择刷机包文件")
    img_path = os.path.abspath(img_path)
    info = info or inspect_raw_image(img_path)
    gpt = info["gpt"]
    dst_n = dst["number"]
    dst_total = dst["size"] // SECTOR
    data_first = info["data_first_lba"]
    payload_sectors = info["payload_sectors"]
    payload_bytes = info["payload_bytes"]
    ent_sectors = gpt_entries_sectors(gpt)
    last_usable = dst_total - 2 - ent_sectors
    if last_usable < data_first + 2048:
        raise RuntimeError("目标卡容量太小，无法容纳系统区与数据分区（数据区至少需要 1 MB 空间）")
    real_dst = _raw_capacity(dst_n)
    if real_dst:
        job.log("目标卡实际容量 %.2f GB" % (real_dst / 1073741824.0))
    if real_dst and real_dst < payload_bytes:
        raise RuntimeError(
            "目标卡实际容量 %.2f GB 小于镜像系统区 %.2f GB，无法完整写入，请更换容量足够的正品卡" % (
                real_dst / 1073741824.0, payload_bytes / 1048576.0 / 1024.0))

    job.log("镜像：%s，%s，系统区 %.1f MB（%d 个分区：%s）" % (
        os.path.basename(img_path), info.get("mode_name", "系统区镜像"),
        payload_bytes / 1048576.0,
        len(info["partitions"]),
        "、".join("%s %.0f MB" % (p["name"], p["size_mb"]) for p in info["partitions"])))

    job.progress(phase="清理目标卡分区表", pct=8)
    wipe_target(dst_n, job)
    dst_fd = open_disk(dst_n, write=True)
    try:
        job.progress(phase="正在写入镜像到目标卡", pct=10)
        dst_fd = _write_image_payload(job, img_path, dst_fd, payload_bytes, 10, 42,
                                      dst_label="目标卡 %d" % dst_n, dst_disk=dst_n,
                                      src_offset=0, mask_gpt=True)
        if job.cancel_event.is_set():
            raise Cancelled()
        job.progress(phase="清理数据分区起始区", pct=42.5)
        # The image's own backup GPT lies at data_first inside the new data
        # partition; clear it before creating the fresh exFAT volume.
        _, dst_fd = _io_with_retry(
            job, dst_fd, dst_n, True, "清理数据区起始扇区",
            lambda f: write_exact_at(f, data_first * SECTOR, b"\x00" * (64 * SECTOR)))
        job.progress(phase="校验引导程序", pct=43)
        boot_len = min(payload_sectors, 32768) * SECTOR
        with open(img_path, "rb") as f:
            src_boot = f.read(boot_len)
        verify_region_bytes(job, src_boot, dst_fd, "引导区", skip_gpt=True)
        job.progress(phase="重建分区表（新建/扩展 banana-data）", pct=45)
        adapted = build_repair_gpt(gpt, dst_total, uuid.uuid4().bytes_le, data_first,
                                   log_fn=job.log)
        write_adapted_gpt(dst_fd, adapted)
        os.close(dst_fd)
        dst_fd = None
    finally:
        if dst_fd is not None:
            os.close(dst_fd)

    job.progress(phase="刷新分区表", pct=47)
    rescan_disk(dst_n, job)
    part_no = adapted["data_part_no"]
    job.progress(phase="格式化数据分区（exFAT）", pct=60)
    format_data_partition(dst_n, part_no, job)
    job.progress(phase="完成", pct=100)
    job.log("镜像恢复完成：系统区已写入并通过引导区逐字节校验，%s 分区已新建/exFAT 格式化并占满目标卡剩余容量" % DATA_PART_NAME)
    return {"mode": info.get("mode_name", "系统区镜像"), "target_disk": dst_n}


def _choose_spool_path(src_path: str):
    """Create a temp file for unpacking, preferring the package's own drive."""
    dirs = []
    src_dir = os.path.dirname(os.path.abspath(src_path))
    if src_dir:
        dirs.append(src_dir)
    dirs.append(tempfile.gettempdir())
    last = None
    for d in dirs:
        try:
            if os.path.isdir(d) and os.access(d, os.W_OK):
                return tempfile.mkstemp(prefix="bnm_unpack_", suffix=".img.tmp", dir=d)
        except OSError as e:
            last = e
    raise RuntimeError("无法创建临时解压文件（请检查磁盘空间与写入权限）：%s" % last)


def _decompress_gzip_package(job: Job, src_path: str, pct0: float = 0.0,
                             pct1: float = 10.0, spool_dir: str = None) -> str:
    """Stream-decompress a gzip package to a temp file and return its path."""
    fd, tmp = (tempfile.mkstemp(prefix="bnm_unpack_", suffix=".img.tmp", dir=spool_dir)
               if spool_dir else _choose_spool_path(src_path))
    expected = _gzip_uncompressed_size(src_path) or 0
    done = 0
    t0 = time.time()
    last = 0.0
    try:
        with os.fdopen(fd, "wb") as fo, gzip.open(src_path, "rb") as fi:
            while True:
                if job.cancel_event.is_set():
                    raise Cancelled()
                buf = fi.read(4 * 1024 * 1024)
                if not buf:
                    break
                fo.write(buf)
                done += len(buf)
                now = time.time()
                if now - last >= 0.15:
                    rel = min(1.0, done / expected) if expected > 0 else 0.0
                    speed = done / max(now - t0, 1e-6)
                    job.progress(phase="正在解压刷机包（gzip）%d%%" % int(rel * 100),
                                 pct=pct0 + (pct1 - pct0) * rel,
                                 done=done, total=expected or done, speed=speed,
                                 eta=max(0.0, (expected - done) / speed) if (expected > 0 and speed > 0) else 0)
                    last = now
    except Cancelled:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    except (OSError, EOFError, zlib.error) as e:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise RuntimeError("解压 gzip 刷机包失败：%s，文件可能已损坏" % e)
    except Exception:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    job.progress(phase="解压完成", pct=pct1, done=done, total=done)
    return tmp


def op_gzip_package(job: Job, src_path: str, dst: dict):
    """Flash a gzip-compressed package (.img.gz / .bnimg.gz / .gz)."""
    if not is_admin():
        raise RuntimeError("需要管理员权限")
    if not src_path:
        raise RuntimeError("请先选择刷机包文件")
    src_path = os.path.abspath(src_path)
    job.log("gzip 刷机包：%s（%.1f MB），先解压到临时文件再刷写" % (
        os.path.basename(src_path), os.path.getsize(src_path) / 1048576.0))
    job.progress(phase="正在解压刷机包（gzip）", pct=0, done=0, total=0)
    tmp = None
    try:
        tmp = _decompress_gzip_package(job, src_path, 0.0, 10.0)
        inner_size = os.path.getsize(tmp)
        with open(tmp, "rb") as f:
            magic8 = f.read(8)
        job.log("gzip 解压完成：%.1f MB，%s" % (
            inner_size / 1048576.0,
            "内部为 BananaMaker 刷机包" if magic8 == MAGIC else "内部为系统区镜像 (.img)"))
        job.pct_map = (10.0, 100.0)
        if magic8 == MAGIC:
            return op_fromimage(job, tmp, dst)
        return op_raw_image(job, tmp, dst)
    finally:
        if tmp:
            try:
                os.remove(tmp)
            except OSError:
                pass


def _run_job(job: Job, fn):
    try:
        res = fn(job)
        with job.lock:
            job.state = "done"
            job.percent = 100.0
            job.phase = "完成"
            job.finished = time.time()
            job.result = res
        job.log("全部完成")
    except Cancelled:
        with job.lock:
            job.state = "cancelled"
            job.phase = "已取消"
            job.finished = time.time()
        job.log("任务已取消")
    except Exception as e:
        with job.lock:
            job.state = "error"
            job.phase = "失败"
            job.error = str(e)
            job.finished = time.time()
        job.log("错误：" + str(e))
        traceback.print_exc()


# --------------------------------------------------------------------------
# Native file dialogs (comdlg32)
# --------------------------------------------------------------------------

class OPENFILENAMEW(ctypes.Structure):
    _fields_ = [
        ("lStructSize", wintypes.DWORD),
        ("hwndOwner", wintypes.HWND),
        ("hInstance", wintypes.HINSTANCE),
        ("lpstrFilter", wintypes.LPCWSTR),
        ("lpstrCustomFilter", wintypes.LPWSTR),
        ("nMaxCustFilter", wintypes.DWORD),
        ("nFilterIndex", wintypes.DWORD),
        ("lpstrFile", wintypes.LPWSTR),
        ("nMaxFile", wintypes.DWORD),
        ("lpstrFileTitle", wintypes.LPWSTR),
        ("nMaxFileTitle", wintypes.DWORD),
        ("lpstrInitialDir", wintypes.LPCWSTR),
        ("lpstrTitle", wintypes.LPCWSTR),
        ("Flags", wintypes.DWORD),
        ("nFileOffset", wintypes.WORD),
        ("nFileExtension", wintypes.WORD),
        ("lpstrDefExt", wintypes.LPCWSTR),
        ("lCustData", wintypes.LPARAM),
        ("lpfnHook", ctypes.c_void_p),
        ("lpTemplateName", wintypes.LPCWSTR),
        ("pvReserved", ctypes.c_void_p),
        ("dwReserved", wintypes.DWORD),
        ("FlagsEx", wintypes.DWORD),
    ]


def choose_file(mode: str, initial: str = "") -> str:
    """mode: 'save' or 'open'. Returns chosen path or '' if cancelled."""
    try:
        comdlg32 = ctypes.windll.comdlg32
        user32 = ctypes.windll.user32
        func = comdlg32.GetSaveFileNameW if mode == "save" else comdlg32.GetOpenFileNameW
        func.argtypes = [ctypes.POINTER(OPENFILENAMEW)]
        func.restype = wintypes.BOOL

        buf = ctypes.create_unicode_buffer(2048)
        if initial:
            buf.value = initial
        flt = ("刷机包 (*.bnimg;*.img;*.img.gz;*.gz)\x00*.bnimg;*.img;*.img.gz;*.gz\x00"
               "所有文件 (*.*)\x00*.*\x00\x00")
        ofn = OPENFILENAMEW()
        ofn.lStructSize = ctypes.sizeof(OPENFILENAMEW)
        ofn.hwndOwner = user32.GetForegroundWindow()
        ofn.lpstrFilter = flt
        ofn.nFilterIndex = 1
        ofn.lpstrFile = ctypes.cast(buf, wintypes.LPWSTR)
        ofn.nMaxFile = len(buf)
        ofn.lpstrTitle = "选择刷机包 (.bnimg / .img / .img.gz)"
        ofn.lpstrDefExt = "bnimg"
        OFN_EXPLORER = 0x00080000
        OFN_PATHMUSTEXIST = 0x00000800
        OFN_FILEMUSTEXIST = 0x00001000
        OFN_OVERWRITEPROMPT = 0x00000002
        OFN_NOCHANGEDIR = 0x00000008
        flags = OFN_EXPLORER | OFN_PATHMUSTEXIST | OFN_NOCHANGEDIR
        flags |= OFN_OVERWRITEPROMPT if mode == "save" else OFN_FILEMUSTEXIST
        ofn.Flags = flags
        ok = func(ctypes.byref(ofn))
        if not ok:
            return ""
        return buf.value
    except Exception:
        traceback.print_exc()
        return ""


# --------------------------------------------------------------------------
# HTTP API
# --------------------------------------------------------------------------

def _defaults():
    desktop = os.path.join(os.path.expanduser("~"), "Desktop")
    if not os.path.isdir(desktop):
        desktop = os.path.expanduser("~")
    return {"desktop": desktop}


def api_disks():
    try:
        disks = list_disks()
        return {"ok": True, "admin": is_admin(), "disks": disks, "defaults": _defaults()}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def api_image_info(path):
    try:
        if not path:
            return {"ok": False, "error": "请先选择刷机包文件"}
        info = read_package_info(os.path.abspath(path))
        info["created_str"] = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(info["created"]))
        info["source_gb"] = round(info["source_total"] * SECTOR / 1073741824.0, 2)
        info["payload_mb"] = round(info["payload_bytes"] / 1048576.0, 1)
        info["size_mb"] = round(info["size_bytes"] / 1048576.0, 1)
        info["inner_mb"] = round(info.get("inner_size_bytes", info["size_bytes"]) / 1048576.0, 1)
        info["path"] = os.path.abspath(path)
        return {"ok": True, "info": info}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def api_md5(path):
    try:
        path = (path or "").strip()
        if not path or not os.path.isfile(path):
            return {"ok": False, "error": "刷机包文件不存在"}
        t0 = time.time()
        digest = file_md5(path)
        return {"ok": True, "md5": digest, "size": os.path.getsize(path),
                "elapsed": round(time.time() - t0, 1)}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def api_start(data: dict, lang: str = "zh"):
    """One-click flash: any valid package may be flashed.  The MD5 is recomputed
    and must match the value shown at confirmation (guards against the file being
    swapped after confirmation)."""
    global JOB
    try:
        if not is_admin():
            return {"ok": False, "error": "需要管理员权限，请点击右上角“以管理员身份重启”"}
        with JOB_LOCK:
            if JOB is not None and JOB.state == "running":
                return {"ok": False, "error": "已有刷机任务正在进行，请等待完成或先取消"}
            path = (data.get("path") or "").strip()
            if not path:
                return {"ok": False, "error": "请先选择刷机包"}
            path = os.path.abspath(path)
            if not os.path.isfile(path):
                return {"ok": False, "error": "刷机包文件不存在"}
            shown_md5 = str(data.get("md5") or "").strip().lower()
            actual_md5 = file_md5(path)
            if not shown_md5 or shown_md5 != actual_md5:
                return {"ok": False, "error": (
                    "刷机包 MD5 与确认时不一致，文件可能已被替换或修改，已中止。\n"
                    "确认时 MD5：%s\n当前文件 MD5：%s" % (shown_md5 or "(空)", actual_md5))}
            dst_n = int(data.get("dst"))
            disks = list_disks()
            info = read_package_info(path)
            dst = find_disk_info(disks, dst_n)
            if dst["system"] or dst["boot"]:
                raise RuntimeError("不能选择系统盘作为目标卡")
            if not dst.get("removable"):
                raise RuntimeError("目标卡必须是 USB/SD 读卡器中的外置存储卡（不支持内置磁盘）")
            title = "一键刷机 · " + info["mode_name"]
            kind = info.get("kind") or "bnimg"
            gz = bool(info.get("gzip"))
            job = Job("flash", title, {"dst": dst["number"], "path": path,
                                       "md5": actual_md5, "format": kind, "gzip": gz})
            job.log("刷机包 MD5：%s" % actual_md5)
            if gz:
                fn = lambda j: op_gzip_package(j, path, dst)
            elif kind == "raw":
                fn = lambda j: op_raw_image(j, path, dst)
            else:
                fn = lambda j: op_fromimage(j, path, dst)
            JOB = job
            t = threading.Thread(target=_run_job, args=(job, fn), daemon=True)
            t.start()
            return {"ok": True, "job": job.snapshot(lang), "md5": actual_md5}
    except Exception as e:
        return {"ok": False, "error": str(e)}


class Handler(BaseHTTPRequestHandler):
    server_version = APP_NAME + "/" + VERSION

    def log_message(self, fmt, *args):
        pass

    def _send(self, code, body, ctype="application/json; charset=utf-8"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        elif isinstance(body, str):
            body = body.encode("utf-8")
        try:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _lang(self):
        return "en" if (self.headers.get("X-Banana-Lang") or "").strip().lower() == "en" else "zh"

    def _read_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0:
            return {}
        raw = self.rfile.read(min(n, 1024 * 1024))
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            return {}

    def do_GET(self):
        p = urlparse(self.path)
        lang = self._lang()
        if p.path in ("/", "/index.html"):
            self._send(200, HTML_PAGE, "text/html; charset=utf-8")
        elif p.path == "/api/ping":
            self._send(200, {"ok": True, "app": APP_NAME, "version": VERSION})
        elif p.path == "/api/disks":
            self._send(200, _localize(api_disks(), lang))
        elif p.path == "/api/job":
            snap = JOB.snapshot(lang) if JOB is not None else None
            self._send(200, {"ok": True, "job": snap, "admin": is_admin()})
        elif p.path == "/api/image_info":
            qs = parse_qs(p.query)
            self._send(200, _localize(api_image_info((qs.get("path") or [""])[0]), lang))
        elif p.path == "/api/md5":
            qs = parse_qs(p.query)
            self._send(200, _localize(api_md5((qs.get("path") or [""])[0]), lang))
        else:
            self._send(404, {"ok": False, "error": "not found"})

    def do_POST(self):
        p = urlparse(self.path)
        lang = self._lang()
        data = self._read_json()
        if p.path == "/api/start":
            self._send(200, _localize(api_start(data, lang), lang))
        elif p.path == "/api/job/cancel":
            if JOB is not None and JOB.state == "running":
                JOB.cancel_event.set()
                return self._send(200, {"ok": True})
            self._send(200, _localize({"ok": False, "error": "没有正在运行的任务"}, lang))
        elif p.path == "/api/browse":
            mode = data.get("mode") or "open"
            path = choose_file(mode, (data.get("initial") or "").strip())
            self._send(200, {"ok": bool(path), "path": path, "cancelled": not path})
        elif p.path == "/api/exit":
            self._send(200, {"ok": True})
            threading.Timer(0.35, lambda: os._exit(0)).start()
        elif p.path == "/api/elevate":
            self._send(200, _localize(_elevate(), lang))
        else:
            self._send(404, {"ok": False, "error": "not found"})


def _elevate():
    if is_admin():
        return {"ok": True, "already": True}
    try:
        if getattr(sys, "frozen", False):
            exe = sys.executable
            params = ""
        else:
            exe = sys.executable
            params = '"%s"' % os.path.abspath(sys.argv[0])
        r = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe, params or None, None, 1)
        if r <= 32:
            return {"ok": False, "error": "无法请求管理员权限"}
        threading.Timer(0.6, lambda: os._exit(0)).start()
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": str(e)}


# --------------------------------------------------------------------------
# Frontend (single page, no external assets)
# --------------------------------------------------------------------------

HTML_PAGE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BananaMaker · 一键刷机</title>
<style>
:root{
  --bg:#f5f2e9; --panel:#ffffff; --ink:#1d2330; --muted:#707689; --faint:#9aa0b0;
  --line:#e8e2d4; --line2:#f0ece1;
  --gold:#f0b429; --gold-deep:#b97b00; --gold-soft:#fff5d6; --gold-line:#f3d98a;
  --green:#17835a; --green-soft:#e7f6ee; --green-line:#a9e0c5;
  --red:#cc3d3d; --red-soft:#fdeeee; --red-line:#f2bcbc;
  --blue:#2b6cb0; --blue-soft:#ecf3fb;
  --radius:20px; --shadow:0 12px 34px rgba(40,35,15,.07),0 2px 6px rgba(40,35,15,.05);
}
*{box-sizing:border-box}
html,body{margin:0;min-height:100%}
body{
  font-family:"Segoe UI Variable Text","Segoe UI","Microsoft YaHei UI","Microsoft YaHei",system-ui,sans-serif;
  color:var(--ink); font-size:15px; line-height:1.55;
  background:
    radial-gradient(1100px 460px at 88% -12%, #ffe8a3 0%, rgba(255,232,163,0) 62%),
    radial-gradient(900px 480px at -8% 108%, #dff0e2 0%, rgba(223,240,226,0) 58%),
    var(--bg);
  min-height:100vh;
}
.wrap{max-width:1080px;margin:0 auto;padding:26px 22px 46px}
header{display:flex;align-items:center;justify-content:space-between;gap:18px;margin-bottom:22px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:14px}
.logo{width:58px;height:58px;border-radius:19px;display:grid;place-items:center;
  background:linear-gradient(150deg,#ffd75e,#f2a71b 72%);box-shadow:0 9px 22px rgba(226,158,10,.32)}
.brand h1{font-size:25px;margin:0;letter-spacing:-.4px;font-weight:800}
.brand .sub{color:var(--muted);font-size:13px;margin-top:2px}
.head-right{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.badge{display:inline-flex;align-items:center;gap:6px;font-size:12.5px;font-weight:600;
  padding:6px 12px;border-radius:999px;border:1px solid transparent;white-space:nowrap}
.badge.ok{background:var(--green-soft);color:var(--green);border-color:var(--green-line)}
.badge.bad{background:var(--red-soft);color:var(--red);border-color:var(--red-line)}
.btn{border:1px solid var(--line);background:#fff;color:var(--ink);border-radius:12px;
  padding:9px 16px;font-size:14px;font-weight:600;cursor:pointer;font-family:inherit;
  display:inline-flex;align-items:center;justify-content:center;gap:7px;transition:.16s;white-space:nowrap}
.btn:hover:not(:disabled){border-color:#cdc4ae;background:#fcfaf4;transform:translateY(-1px)}
.btn:disabled{opacity:.5;cursor:not-allowed}
.btn.primary{background:linear-gradient(150deg,#ffcf55,#f0aa1f);border-color:#e0a01a;color:#2a2004;
  box-shadow:0 6px 16px rgba(226,160,20,.26)}
.btn.primary:hover:not(:disabled){filter:brightness(1.03);background:linear-gradient(150deg,#ffd463,#f3ae25)}
.btn.danger{background:var(--red);border-color:var(--red);color:#fff;box-shadow:0 6px 16px rgba(204,61,61,.22)}
.btn.danger:hover:not(:disabled){background:#b93636;border-color:#b93636}
.btn.ghost{background:transparent}
.btn.sm{padding:6px 12px;font-size:13px;border-radius:10px}
.btn.big{padding:14px 30px;font-size:16px;border-radius:15px;min-width:190px}

.banner{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;
  background:var(--red-soft);border:1px solid var(--red-line);color:#8f2929;border-radius:14px;
  padding:11px 16px;margin-bottom:16px;font-size:14px}
.hidden{display:none !important}

.tabs{display:inline-flex;background:#ece7d9;border-radius:16px;padding:5px;gap:4px;margin-bottom:18px;flex-wrap:wrap}
.tab-btn{border:none;background:transparent;border-radius:12px;padding:10px 22px;font-size:14.5px;font-weight:700;
  color:#6f6a57;cursor:pointer;font-family:inherit;transition:.16s;display:flex;align-items:center;gap:8px}
.tab-btn:hover{color:var(--ink)}
.tab-btn.active{background:#fff;color:var(--ink);box-shadow:0 3px 10px rgba(50,40,10,.1)}
.tab-btn .num{width:20px;height:20px;border-radius:50%;background:rgba(0,0,0,.07);display:grid;place-items:center;
  font-size:11.5px;font-weight:800}
.tab-btn.active .num{background:var(--gold);color:#2a2004}

section.tab{display:none;animation:fade .22s ease}
section.tab.active{display:block}
@keyframes fade{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}

.grid2{display:grid;grid-template-columns:1fr 1fr;gap:16px}
@media (max-width:780px){.grid2{grid-template-columns:1fr}}
.panel{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);padding:18px 18px 17px;
  box-shadow:var(--shadow)}
.panel.target{border-color:#f1cdcd;background:linear-gradient(180deg,#fffafa,#fff 70px)}
.panel-head{display:flex;align-items:center;justify-content:space-between;margin-bottom:11px;gap:8px}
.panel-title{display:flex;align-items:center;gap:9px;font-weight:800;font-size:15.5px}
.step-dot{width:24px;height:24px;border-radius:8px;background:var(--gold-soft);color:var(--gold-deep);
  display:grid;place-items:center;font-size:12.5px;font-weight:800;border:1px solid var(--gold-line)}
.panel.target .step-dot{background:var(--red-soft);color:var(--red);border-color:var(--red-line)}
.hint{font-size:12.5px;color:var(--muted)}

select.disk-select{width:100%;appearance:none;-webkit-appearance:none;border:1.5px solid var(--line);border-radius:13px;
  padding:11px 40px 11px 14px;font-size:14.5px;font-weight:600;font-family:inherit;color:var(--ink);
  background:#fff url("data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='%236b7280' stroke-width='2.4' stroke-linecap='round' stroke-linejoin='round'><polyline points='6 9 12 15 18 9'/></svg>") no-repeat right 14px center;
  cursor:pointer;transition:.15s}
select.disk-select:hover{border-color:#d6cbb2}
select.disk-select:focus{outline:none;border-color:var(--gold);box-shadow:0 0 0 4px rgba(240,180,41,.18)}
select.disk-select:disabled{background-color:#f6f4ee;color:var(--muted);cursor:not-allowed}
.disk-info{margin-top:12px;border:1px solid var(--line2);background:#fbf9f3;border-radius:14px;padding:12px 13px;min-height:96px}
.di-top{display:flex;justify-content:space-between;align-items:flex-start;gap:10px}
.di-model{font-weight:700;font-size:14.5px;word-break:break-all}
.di-sub{font-size:12.5px;color:var(--muted);margin-top:2px}
.role{font-size:11.5px;font-weight:700;padding:3px 9px;border-radius:999px;white-space:nowrap;flex:none}
.role.src{background:var(--green-soft);color:var(--green);border:1px solid var(--green-line)}
.role.dst{background:var(--red-soft);color:var(--red);border:1px solid var(--red-line)}
.parts{display:flex;flex-wrap:wrap;gap:6px;margin-top:10px}
.part{display:inline-flex;align-items:center;gap:5px;background:#fff;border:1px solid var(--line);
  border-radius:9px;padding:3px 8px;font-size:12px;color:#4b5060}
.part b{color:var(--gold-deep);font-weight:800}
.part em{font-style:normal;color:var(--muted);font-size:11.5px}
.part i{font-style:normal;color:var(--blue);font-size:11px;font-weight:600}
.empty{color:var(--faint);font-size:13.5px;display:flex;align-items:center;justify-content:center;height:70px}

.modes{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:16px}
@media (max-width:680px){.modes{grid-template-columns:1fr}}
.mode-card{position:relative;display:flex;gap:12px;align-items:flex-start;border:1.5px solid var(--line);
  border-radius:16px;padding:14px 15px;cursor:pointer;background:#fff;transition:.16s;user-select:none}
.mode-card:hover{border-color:#d8cdb2;background:#fdfbf6}
.mode-card input{position:absolute;opacity:0;pointer-events:none}
.mode-radio{width:19px;height:19px;border-radius:50%;border:2px solid #cfc6b2;flex:none;margin-top:2px;
  display:grid;place-items:center;transition:.15s;background:#fff}
.mode-radio::after{content:"";width:9px;height:9px;border-radius:50%;background:var(--gold);transform:scale(0);transition:.15s}
.mode-card.checked{border-color:var(--gold);background:var(--gold-soft);box-shadow:0 0 0 3px rgba(240,180,41,.14)}
.mode-card.checked .mode-radio{border-color:var(--gold-deep)}
.mode-card.checked .mode-radio::after{transform:scale(1)}
.mode-title{font-weight:800;font-size:14.5px;display:flex;align-items:center;gap:7px;flex-wrap:wrap}
.mode-desc{font-size:12.8px;color:var(--muted);margin-top:3px;line-height:1.55}
.pill{font-size:11px;font-weight:700;padding:1px 8px;border-radius:999px;background:var(--gold);color:#2a2004}
.pill.green{background:var(--green-soft);color:var(--green);border:1px solid var(--green-line)}
.warnbox{display:flex;gap:10px;align-items:flex-start;background:#fffaf0;border:1px solid var(--gold-line);
  border-radius:14px;padding:11px 14px;font-size:13px;color:#6b5312;margin-top:16px}
.warnbox.red{background:var(--red-soft);border-color:var(--red-line);color:#8c2d2d}
.warnbox svg{flex:none;margin-top:1px}

.field{margin-top:14px}
.field label{display:block;font-size:13px;font-weight:700;color:#4b5060;margin-bottom:6px}
.path-row{display:flex;gap:8px}
.path-row input{flex:1;min-width:0;border:1.5px solid var(--line);border-radius:13px;padding:11px 13px;
  font-size:13.5px;font-family:Consolas,"Cascadia Mono",monospace;color:var(--ink);background:#fff;outline:none;transition:.15s}
.path-row input:focus{border-color:var(--gold);box-shadow:0 0 0 4px rgba(240,180,41,.16)}
.path-row input:disabled{background:#f6f4ee;color:var(--muted)}
.img-info{margin-top:11px;border:1px solid var(--line2);background:#fbf9f3;border-radius:14px;padding:12px 14px;font-size:13px;min-height:52px}
.img-info .kv{display:flex;flex-wrap:wrap;gap:6px 18px}
.img-info .kv div{display:flex;gap:6px}
.img-info .kv span{color:var(--muted)}
.img-info .kv b{font-weight:700}
.img-info .err{color:var(--red);font-size:13px}
.action-bar{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-top:18px;
  background:#fff;border:1px solid var(--line);border-radius:var(--radius);padding:15px 18px;box-shadow:var(--shadow);flex-wrap:wrap}
.action-note{font-size:13px;color:var(--muted);max-width:560px}
.action-note b{color:var(--ink)}
footer{margin-top:26px;text-align:center;color:var(--faint);font-size:12.5px;line-height:1.8}

/* modals */
.modal{position:fixed;inset:0;z-index:50;background:rgba(26,24,16,.46);backdrop-filter:blur(5px);
  display:flex;align-items:center;justify-content:center;padding:20px}
.dialog{width:min(520px,100%);background:#fff;border-radius:22px;box-shadow:0 30px 80px rgba(0,0,0,.25);
  padding:22px 22px 18px;animation:pop .2s ease;max-height:92vh;display:flex;flex-direction:column}
.dialog.wide{width:min(680px,100%)}
@keyframes pop{from{opacity:0;transform:translateY(8px) scale(.985)}to{opacity:1;transform:none}}
.dialog-head{display:flex;gap:13px;align-items:flex-start}
.dialog-icon{width:42px;height:42px;border-radius:14px;flex:none;display:grid;place-items:center;font-size:20px;font-weight:800}
.dialog-icon.warn{background:var(--red-soft);color:var(--red)}
.dialog-icon.run{background:var(--gold-soft);color:var(--gold-deep)}
.dialog-icon.ok{background:var(--green-soft);color:var(--green)}
.dialog-icon.err{background:var(--red-soft);color:var(--red)}
.dialog h2{font-size:18px;margin:0;font-weight:800}
.dialog .muted{color:var(--muted);font-size:13px;margin:3px 0 0}
.dialog-body{margin:15px 0 4px;font-size:14px;line-height:1.7;color:#3b4152}
.dialog-body .big-warn{background:var(--red-soft);border:1px solid var(--red-line);color:#8c2d2d;
  border-radius:13px;padding:11px 14px;font-weight:700;margin:10px 0;font-size:14px}
.summary{background:#fbf8f0;border:1px solid var(--line);border-radius:14px;padding:11px 14px;margin:10px 0;font-size:13.5px}
.summary .row{display:flex;justify-content:space-between;gap:12px;padding:3px 0}
.summary .row span{color:var(--muted)}
.summary .row b{text-align:right;word-break:break-all}
.check{display:flex;align-items:flex-start;gap:9px;font-size:13.5px;font-weight:600;cursor:pointer;
  margin-top:12px;user-select:none}
.check input{width:17px;height:17px;margin-top:1px;accent-color:var(--red)}
.dialog-foot{display:flex;justify-content:flex-end;gap:10px;margin-top:16px;flex-wrap:wrap}
.run-pct{margin-left:auto;font-size:26px;font-weight:800;letter-spacing:-.5px;color:var(--gold-deep);font-variant-numeric:tabular-nums}
.run-pct.ok{color:var(--green)}
.run-pct.err{color:var(--red)}
.bar{height:12px;border-radius:999px;background:#efe9db;overflow:hidden;margin-top:14px}
.bar>div{height:100%;width:0%;border-radius:999px;background:linear-gradient(90deg,#ffd15c,#f0a51a);
  transition:width .22s ease;position:relative;overflow:hidden}
.bar>div::after{content:"";position:absolute;inset:0;background:linear-gradient(90deg,transparent,rgba(255,255,255,.45),transparent);
  animation:shine 1.4s linear infinite}
.bar.done>div::after,.bar.err>div::after{animation:none}
.bar.done>div{background:linear-gradient(90deg,#27a871,#17835a)}
.bar.err>div{background:var(--red)}
@keyframes shine{from{transform:translateX(-100%)}to{transform:translateX(100%)}}
.stats{display:flex;gap:18px;flex-wrap:wrap;margin-top:10px;font-size:13px;color:var(--muted);font-variant-numeric:tabular-nums}
.stats b{color:var(--ink)}
.log{margin:12px 0 0;background:#101725;color:#cbd5e1;border-radius:14px;padding:12px 14px;font-size:12.2px;
  line-height:1.65;font-family:Consolas,"Cascadia Mono","Microsoft YaHei UI",monospace;height:176px;overflow:auto;white-space:pre-wrap;word-break:break-word}
.log .errline{color:#fca5a5}
.result-banner{margin-top:12px;border-radius:13px;padding:10px 14px;font-size:13.5px;font-weight:600;display:none}
.result-banner.ok{display:block;background:var(--green-soft);border:1px solid var(--green-line);color:var(--green)}
.result-banner.err{display:block;background:var(--red-soft);border:1px solid var(--red-line);color:#8c2d2d;white-space:pre-wrap}
.spin{animation:spin 1.1s linear infinite;display:inline-block}
@keyframes spin{to{transform:rotate(360deg)}}
</style>
<style>
.md5-box{background:#101725;color:#e8edf6;border-radius:16px;padding:13px 15px;margin:4px 0 12px}
.md5-label{font-size:12px;color:#9fb0c8;letter-spacing:.02em}
.md5-val{font-family:Consolas,"Cascadia Mono",monospace;font-size:19px;font-weight:700;color:#ffd15c;
  word-break:break-all;margin-top:5px;line-height:1.45;user-select:all}
.md5-file{font-size:12px;color:#93a4bb;margin-top:5px;word-break:break-all}
.pwd-err{margin-top:9px;background:var(--red-soft);border:1px solid var(--red-line);color:#8c2d2d;
  border-radius:11px;padding:8px 11px;font-size:13px;white-space:pre-wrap;font-weight:600}
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="brand">
      <div class="logo">
        <svg width="32" height="32" viewBox="0 0 64 64" fill="none">
          <path d="M38 5 L15 34 h11 L21 59 L49 27 H35 Z" fill="#2a2004" opacity=".9"/>
          <path d="M35 12 L20 32 h8 l-3 13 L41 27 h-9 z" fill="#fff8e1" opacity=".5"/>
        </svg>
      </div>
      <div>
        <h1>BananaMaker</h1>
        <div class="sub">一键刷机 · 写入 BananaOS 刷机包到 TF 卡　<span id="verLabel"></span></div>
      </div>
    </div>
    <div class="head-right">
      <button class="btn sm ghost" id="langBtn" title="切换界面语言 / Switch UI language">English</button>
      <span id="adminBadge" class="badge ok">检测权限中…</span>
      <button class="btn sm" id="refreshBtn" data-zh="刷新存储卡" data-en="Refresh cards" data-zh-title="重新扫描存储卡" data-en-title="Rescan removable cards">刷新存储卡</button>
      <button class="btn sm ghost" id="exitBtn" data-zh="退出程序" data-en="Exit">退出程序</button>
    </div>
  </header>

  <div id="adminBanner" class="banner hidden">
    <span data-zh="当前没有管理员权限，无法写入存储卡。" data-en="No administrator rights; cannot write to the card.">当前没有管理员权限，无法写入存储卡。</span>
    <button class="btn sm danger" id="elevateBtn" data-zh="以管理员身份重启" data-en="Restart as Administrator">以管理员身份重启</button>
  </div>

  <div class="grid2">
    <div class="panel">
      <div class="panel-head">
        <div class="panel-title"><span class="step-dot">1</span><span data-zh="选择刷机包" data-en="Select package">选择刷机包</span></div>
        <span class="hint">.bnimg / .img / .img.gz</span>
      </div>
      <div class="path-row">
        <input type="text" id="pkgPath" data-zh-ph="选择或填写刷机包路径（.bnimg、.img、.img.gz、.gz）" data-en-ph="Select or enter a package path (.bnimg, .img, .img.gz, .gz)" placeholder="选择或填写刷机包路径（.bnimg、.img、.img.gz、.gz）" spellcheck="false">
        <button class="btn" id="pkgBrowse" data-zh="浏览…" data-en="Browse…">浏览…</button>
      </div>
      <div class="img-info" id="pkgInfo" data-zh="选择刷机包后显示刷机包信息。" data-en="Package information appears here after you choose a package.">选择刷机包后显示刷机包信息。</div>
    </div>
    <div class="panel target">
      <div class="panel-head">
        <div class="panel-title"><span class="step-dot">2</span><span data-zh="目标卡（将被覆盖）" data-en="Target card (will be erased)">目标卡（将被覆盖）</span></div>
        <span class="hint" data-zh="要刷入系统的 TF 卡" data-en="TF card to flash">要刷入系统的 TF 卡</span>
      </div>
      <select id="dstDisk" class="disk-select"></select>
      <div class="disk-info" id="dstInfo"></div>
    </div>
  </div>

  <div class="warnbox">
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="12" cy="12" r="9"/><path d="M12 8v5"/><circle cx="12" cy="16.5" r=".6" fill="currentColor"/></svg>
    <span data-zh-html="刷机会&lt;b&gt;完全覆盖目标卡&lt;/b&gt;上的所有分区和数据，无法恢复。请先关闭 DiskGenius、资源管理器窗口等占用该卡的软件；刷机过程中请保持读卡器连接稳定。" data-en-html="Flashing &lt;b&gt;completely erases all partitions and data&lt;/b&gt; on the target card, with no recovery. Close DiskGenius, Explorer windows and other apps using the card first; keep the reader connected during flashing.">刷机会<b>完全覆盖目标卡</b>上的所有分区和数据，无法恢复。请先关闭 DiskGenius、资源管理器窗口等占用该卡的软件；刷机过程中请保持读卡器连接稳定。</span>
  </div>

  <div class="action-bar">
    <div class="action-note" id="mainNote" data-zh="选择刷机包和目标卡后，点击「一键刷机」。" data-en="Choose a package and a target card, then click “One-click flash”.">选择刷机包和目标卡后，点击「一键刷机」。</div>
    <button class="btn primary big" id="flashStart" data-zh="一键刷机" data-en="One-click flash">一键刷机</button>
  </div>

  <footer>
    BananaMaker <span id="footVer">v1.1.1</span> · <span data-zh="仅支持 Windows · 需要管理员权限 · 支持 .bnimg、.img、.img.gz（gzip 压缩包）" data-en="Windows only · Administrator rights required · supports .bnimg, .img, .img.gz (gzip)">仅支持 Windows · 需要管理员权限 · 支持 .bnimg、.img、.img.gz（gzip 压缩包）</span><br>
    <span data-zh="刷机前计算并显示刷机包 MD5（不限制刷机包来源，请与发布者提供的 MD5 核对）· 开始写入前复核确认时的 MD5 防止文件被替换 · 系统区写入后逐字节校验引导程序 · 数据分区自动占满目标卡剩余容量" data-en="Package MD5 is computed and shown before flashing (any source is allowed; compare with the MD5 published by the distributor) · MD5 is rechecked before writing · boot area is verified byte-for-byte · data partition fills the remaining card capacity">刷机前计算并显示刷机包 MD5（不限制刷机包来源，请与发布者提供的 MD5 核对）· 开始写入前复核确认时的 MD5 防止文件被替换 · 系统区写入后逐字节校验引导程序 · 数据分区自动占满目标卡剩余容量</span>
  </footer>
</div>

<!-- auth modal: md5 + password -->
<div id="authModal" class="modal hidden">
  <div class="dialog">
    <div class="dialog-head">
      <div class="dialog-icon warn">⚡</div>
      <div>
        <h2 data-zh="一键刷机 · 确认" data-en="One-click flash · Confirm">一键刷机 · 确认</h2>
        <p class="muted" data-zh="请核对刷机包 MD5 与目标卡信息后开始刷机" data-en="Check the package MD5 and target card details before flashing">请核对刷机包 MD5 与目标卡信息后开始刷机</p>
      </div>
    </div>
    <div class="dialog-body">
      <div class="md5-box">
        <div class="md5-label" data-zh="刷机包 MD5（唯一标识，请与发布者 / QQ群 1060476947 公布的 MD5 核对）" data-en="Package MD5 (unique identifier; compare with the MD5 published by the distributor / QQ group 1060476947)">刷机包 MD5（唯一标识，请与发布者 / QQ群 1060476947 公布的 MD5 核对）</div>
        <div class="md5-val" id="authMd5">—</div>
        <div class="md5-file" id="authFile"></div>
      </div>
      <div class="summary" id="authSummary"></div>
      <div class="big-warn" id="authWarn" data-zh="目标卡上的所有分区和数据都将被永久清除！" data-en="All partitions and data on the target card will be permanently erased!">目标卡上的所有分区和数据都将被永久清除！</div>
      <div class="pwd-err hidden" id="authErr" style="margin-top:12px"></div>
    </div>
    <div class="dialog-foot">
      <button class="btn ghost" id="authCancel" data-zh="取消" data-en="Cancel">取消</button>
      <button class="btn primary" id="authOk" data-zh="开始刷机" data-en="Start flashing">开始刷机</button>
    </div>
  </div>
</div>

<!-- run modal -->
<div id="runModal" class="modal hidden">
  <div class="dialog wide">
    <div class="dialog-head">
      <div class="dialog-icon run" id="runIcon"><span class="spin">◐</span></div>
      <div style="min-width:0">
        <h2 id="runTitle" data-zh="正在刷机" data-en="Flashing">正在刷机</h2>
        <p class="muted" id="runPhase" data-zh="准备中…" data-en="Preparing…">准备中…</p>
      </div>
      <div class="run-pct" id="runPct">0%</div>
    </div>
    <div class="bar" id="runBarWrap"><div id="runBar"></div></div>
    <div class="stats">
      <span id="runSize"></span>
      <span id="runSpeed"></span>
      <span id="runEta"></span>
      <span id="runElapsed"></span>
    </div>
    <div class="result-banner" id="runResult"></div>
    <pre class="log" id="runLog"></pre>
    <div class="dialog-foot">
      <button class="btn ghost" id="runCancel" data-zh="取消任务" data-en="Cancel task">取消任务</button>
      <button class="btn primary" id="runClose" disabled data-zh="关闭" data-en="Close">关闭</button>
    </div>
  </div>
</div>

<script>
const $ = id => document.getElementById(id);
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));

const LANG_KEY = 'bananamaker.lang';
let LANG = (function(){
  try { const v = localStorage.getItem(LANG_KEY); if (v === 'zh' || v === 'en') return v; } catch(e){}
  return /^zh/i.test(navigator.language || '') ? 'zh' : 'en';
})();
const EN_TEXT = {" 秒":" s"," 分 ":"m "," 小时 ":" h "," 分":" m","未检测到可用存储卡":"No removable card detected","磁盘 ":"Disk ","<div class=\"empty\">未检测到可用存储卡，请插入 TF 卡后点击「刷新存储卡」</div>":"<div class=\"empty\">No removable card detected; insert a TF card and click “Refresh cards”</div>","分区":"Partition","<div class=\"di-sub\">磁盘 ":"<div class=\"di-sub\">Disk "," · 脱机（刷机前会自动联机）":" · offline (brought online before flashing)","<span class=\"role dst\">写入目标</span></div>":"<span class=\"role dst\">Target</span></div>","<span class=\"hint\">无分区信息</span>":"<span class=\"hint\">No partition info</span>","刷机任务正在进行，请等待完成。":"A flash task is in progress; please wait for it to finish.","正在计算刷机包 MD5，大文件可能需要几十秒，请稍候…":"Computing package MD5; large files may take tens of seconds…","选择刷机包和目标卡后，点击「一键刷机」。":"Choose a package and a target card, then click “One-click flash”.","<b>未检测到可用存储卡</b>，请插入 TF 卡后点击右上角「刷新存储卡」。":"<b>No removable card detected</b>; insert a TF card and click “Refresh cards” at the top right.","将把刷机包写入 <b>磁盘 ":"Writing the package to <b>Disk ","）；点击「一键刷机」将计算刷机包 MD5 并显示确认信息。":"); click “One-click flash” to compute the package MD5 and show a confirmation.","选择刷机包后显示刷机包信息。":"Package information appears here after you choose a package.","无法读取刷机包":"Cannot read the package","<div><span>类型</span><b>":"<div><span>Type</span><b>","<div><span>镜像大小</span><b>":"<div><span>Image size</span><b>","<div><span>压缩包大小</span><b>":"<div><span>Compressed size</span><b>","<div><span>数据区起始</span><b>LBA ":"<div><span>Data area start</span><b>LBA ","<div><span>修改时间</span><b>":"<div><span>Modified</span><b>","<div class=\"hint\" style=\"margin-top:8px\">分区：":"<div class=\"hint\" style=\"margin-top:8px\">Partitions: ","<div class=\"hint\" style=\"margin-top:4px\">刷机时写入镜像系统区，并新建 banana-data 分区（exFAT）占满目标卡剩余容量。</div>":"<div class=\"hint\" style=\"margin-top:4px\">Flashing writes the image's system area, then creates a banana-data partition (exFAT) filling the remaining card capacity.</div>","<div><span>源卡型号</span><b>":"<div><span>Source model</span><b>","未知":"unknown","<div><span>源卡容量</span><b>":"<div><span>source cardcapacity</span><b>","<div><span>刷机包大小</span><b>":"<div><span>Package size</span><b>","<div><span>解压后大小</span><b>":"<div><span>Uncompressed size</span><b>","<div><span>制作时间</span><b>":"<div><span>Created</span><b>","</div><div class=\"hint\" style=\"margin-top:8px\">点击「一键刷机」将计算刷机包 MD5 并显示确认信息。</div>":"</div><div class=\"hint\" style=\"margin-top:8px\">Click “One-click flash” to compute the package MD5 and show a confirmation.</div>","<div class=\"err\">读取刷机包信息失败</div>":"<div class=\"err\">Failed to read package information</div>","获取存储卡列表失败：":"Failed to get the card list: ","● 管理员权限":"● Administrator","● 无管理员权限":"● No administrator rights","● 连接服务失败":"● Service unavailable","任务运行中，无法重启":"A task is running; cannot restart","提权失败":"Failed to request elevation","任务运行中，请先完成或取消任务":"A task is running; finish or cancel it first","确定退出 BananaMaker？":"Exit BananaMaker?","<div style=\"display:grid;place-items:center;height:100vh;font-family:sans-serif;color:#555\">BananaMaker 已退出，可以关闭此页面。</div>":"<div style=\"display:grid;place-items:center;height:100vh;font-family:sans-serif;color:#555\">BananaMaker has exited; you can close this tab.</div>","请先选择刷机包":"Select a package first","请选择目标卡":"Select a target card","刷机任务正在进行":"A flash task is in progress","<span class=\"spin\">◐</span> 计算 MD5…":"<span class=\"spin\">◐</span> Computing MD5…","读取刷机包失败：":"Failed to read package: ","未知错误":"Unknown error","请求失败：":"Request failed: ","一键刷机":"One-click flash","<div class=\"row\"><span>目标卡（将被覆盖）</span><b>磁盘 ":"<div class=\"row\"><span>Target card (will be erased)</span><b>Disk ","<div class=\"row\"><span>刷机包</span><b>":"<div class=\"row\"><span>package</span><b>","目标卡（磁盘 ":"target card(Disk ","）上的所有分区和数据都将被永久清除，无法恢复！":") all partitions and data on it will be permanently erased and cannot be recovered!","无法开始刷机":"Cannot start flashing","正在刷机":"Flashing","准备中…":"Preparing…","刷机":"Flash","已处理 <b>":"Processed <b>","速度 <b>":"Speed <b>","剩余约 <b>":"ETA about <b>","数据量 <b>":"Data: <b>","用时 <b>":"Elapsed <b>","刷机完成！引导区已逐字节校验，目标卡可以直接插回掌机使用。":"Flash complete! The boot area was verified byte-for-byte; the card is ready to use in the handheld."," 刷机包 MD5：":" Package MD5: ","失败：":"Failed: ","任务已取消。目标卡可能处于未完成状态，请重新刷机。":"Task cancelled. The card may be incomplete; please flash it again.","确定取消当前刷机？取消后目标卡可能处于未完成状态，需要重新刷机。":"Cancel the current flash? The card may be left incomplete and need re-flashing.","</b>（":"</b> ("};
function T(zh, en){ return LANG === 'en' ? en : zh; }
function TT(s){ return LANG === 'en' ? (EN_TEXT[s] || s) : s; }
function fetchApi(url, opt){
  opt = opt || {};
  opt.headers = Object.assign({}, opt.headers || {}, {'X-Banana-Lang': LANG});
  return fetch(url, opt);
}
function applyLang(redraw){
  document.documentElement.lang = LANG === 'en' ? 'en' : 'zh-CN';
  document.title = LANG === 'en' ? 'BananaMaker - One-click flasher' : 'BananaMaker - 一键刷机';
  document.querySelectorAll('[data-zh]').forEach(el => { el.textContent = LANG === 'en' ? (el.dataset.en || el.dataset.zh) : el.dataset.zh; });
  document.querySelectorAll('[data-zh-html]').forEach(el => { el.innerHTML = LANG === 'en' ? (el.dataset.enHtml || el.dataset.zhHtml) : el.dataset.zhHtml; });
  document.querySelectorAll('[data-zh-ph]').forEach(el => { el.placeholder = LANG === 'en' ? (el.dataset.enPh || el.dataset.zhPh) : el.dataset.zhPh; });
  document.querySelectorAll('[data-zh-title]').forEach(el => { el.title = LANG === 'en' ? (el.dataset.enTitle || el.dataset.zhTitle) : el.dataset.zhTitle; });
  $('langBtn').textContent = LANG === 'en' ? '中文' : 'English';
  if (redraw){
    updateAll();
    if ($('pkgPath').value.trim()) fetchPkgInfo();
    if (!$('runModal').classList.contains('hidden')) pollJob();
  }
}
$('langBtn').addEventListener('click', () => {
  LANG = LANG === 'en' ? 'zh' : 'en';
  try { localStorage.setItem(LANG_KEY, LANG); } catch(e){}
  applyLang(true);
});
let DISKS = [];
let ADMIN = false;
let JOB = null;
let POLL_TIMER = null;
let JOB_LOGS_LEN = -1;
let LAST_LOG_LEN = -1;
let IMG_INFO = null;
let PKG_MD5 = '';
let SEL_DST = null;
let BUSY = false;

function fmtSize(b){
  b = Number(b || 0);
  if (b >= 1073741824) return (b / 1073741824).toFixed(2) + ' GB';
  if (b >= 1048576) return (b / 1048576).toFixed(1) + ' MB';
  if (b >= 1024) return (b / 1024).toFixed(1) + ' KB';
  return b + ' B';
}
function fmtSpeed(bps){
  bps = Number(bps || 0);
  if (bps >= 1048576) return (bps / 1048576).toFixed(1) + ' MB/s';
  if (bps >= 1024) return (bps / 1024).toFixed(0) + ' KB/s';
  return Math.round(bps) + ' B/s';
}
function fmtEta(s){
  if (s == null || !isFinite(s)) return '--';
  s = Math.round(s);
  if (s < 60) return s + TT(' 秒');
  const m = Math.floor(s / 60), r = s % 60;
  if (m < 60) return m + TT(' 分 ') + String(r).padStart(2, '0') + TT(' 秒');
  return Math.floor(m / 60) + TT(' 小时 ') + (m % 60) + TT(' 分');
}
function selectableDisks(){ return DISKS.filter(d => d.selectable); }
function diskByNo(n){ return DISKS.find(d => String(d.number) === String(n)); }

function fillSelect(el, list, value){
  el.innerHTML = '';
  if (!list.length){
    const o = document.createElement('option');
    o.value = ''; o.textContent = TT('未检测到可用存储卡');
    el.appendChild(o); return;
  }
  list.forEach(d => {
    const o = document.createElement('option');
    o.value = d.number;
    o.textContent = TT('磁盘 ') + d.number + ' · ' + d.model + ' · ' + fmtSize(d.size) + (d.bus ? ' · ' + d.bus : '');
    if (String(d.number) === String(value)) o.selected = true;
    el.appendChild(o);
  });
}

function diskInfoHtml(d){
  if (!d) return TT('<div class="empty">未检测到可用存储卡，请插入 TF 卡后点击「刷新存储卡」</div>');
  const parts = (d.partitions || []).map(p => {
    const label = p.label || p.fs || TT('分区');
    return '<span class="part"><b>#' + p.number + '</b> ' + esc(label) +
      ' <em>' + fmtSize(p.size) + '</em>' + (p.letter ? ' <i>' + esc(p.letter) + ':</i>' : '') + '</span>';
  }).join('');
  return '<div class="di-top"><div><div class="di-model">' + esc(d.model) + '</div>' +
    TT('<div class="di-sub">磁盘 ') + d.number + ' · ' + fmtSize(d.size) + (d.bus ? ' · ' + esc(d.bus) : '') +
    (d.offline ? TT(' · 脱机（刷机前会自动联机）') : '') + '</div></div>' +
    TT('<span class="role dst">写入目标</span></div>') +
    '<div class="parts">' + (parts || TT('<span class="hint">无分区信息</span>')) + '</div>';
}

function normalizeSel(){
  const avail = selectableDisks();
  const nos = avail.map(d => d.number);
  if (!nos.length){ SEL_DST = null; return; }
  if (SEL_DST === null || !nos.includes(Number(SEL_DST))) SEL_DST = nos[0];
}

function renderAll(){
  normalizeSel();
  const avail = selectableDisks();
  fillSelect($('dstDisk'), avail, SEL_DST);
  $('dstInfo').innerHTML = diskInfoHtml(diskByNo(SEL_DST));
  updateAll();
}

function updateAll(){
  const d = diskByNo(SEL_DST);
  const path = $('pkgPath').value.trim();
  const running = !!(JOB && JOB.state === 'running');
  $('flashStart').disabled = BUSY || running || !(path && d);
  if (running) { $('mainNote').textContent = TT('刷机任务正在进行，请等待完成。'); return; }
  if (BUSY) { $('mainNote').innerHTML = TT('正在计算刷机包 MD5，大文件可能需要几十秒，请稍候…'); return; }
  if (!path) $('mainNote').textContent = TT('选择刷机包和目标卡后，点击「一键刷机」。');
  else if (!d) $('mainNote').innerHTML = TT('<b>未检测到可用存储卡</b>，请插入 TF 卡后点击右上角「刷新存储卡」。');
  else $('mainNote').innerHTML = TT('将把刷机包写入 <b>磁盘 ') + d.number + TT('</b>（') + esc(d.model) + ' · ' + fmtSize(d.size) +
    TT('）；点击「一键刷机」将计算刷机包 MD5 并显示确认信息。');
}

/* ---------- package info ---------- */
let pkgTimer = null;
function debouncePkgInfo(){
  clearTimeout(pkgTimer);
  pkgTimer = setTimeout(fetchPkgInfo, 420);
}
async function fetchPkgInfo(){
  const path = $('pkgPath').value.trim();
  IMG_INFO = null; PKG_MD5 = '';
  if (!path){
    $('pkgInfo').textContent = TT('选择刷机包后显示刷机包信息。');
    updateAll(); return;
  }
  try {
    const r = await fetchApi('/api/image_info?path=' + encodeURIComponent(path));
    const j = await r.json();
    if (!j.ok){
      $('pkgInfo').innerHTML = '<div class="err">' + esc(j.error || TT('无法读取刷机包')) + '</div>';
    } else {
      IMG_INFO = j.info;
      const inf = j.info;
      if (inf.kind === 'raw'){
        const plist = (inf.partitions || []).map(p => esc(p.name) + ' ' + p.size_mb + ' MB').join(' · ');
        $('pkgInfo').innerHTML = '<div class="kv">' +
          TT('<div><span>类型</span><b>') + esc(inf.mode_name) + '</b></div>' +
          TT('<div><span>镜像大小</span><b>') + fmtSize(inf.inner_size_bytes) + '</b></div>' +
          (inf.gzip ? TT('<div><span>压缩包大小</span><b>') + fmtSize(inf.size_bytes) + '</b></div>' : '') +
          TT('<div><span>数据区起始</span><b>LBA ') + inf.data_first_lba + '</b></div>' +
          TT('<div><span>修改时间</span><b>') + esc(inf.created_str) + '</b></div>' +
          '</div>' +
          TT('<div class="hint" style="margin-top:8px">分区：') + (plist || '—') + '</div>' +
          TT('<div class="hint" style="margin-top:4px">刷机时写入镜像系统区，并新建 banana-data 分区（exFAT）占满目标卡剩余容量。</div>');
      } else {
        $('pkgInfo').innerHTML = '<div class="kv">' +
          TT('<div><span>类型</span><b>') + esc(inf.mode_name) + '</b></div>' +
          TT('<div><span>源卡型号</span><b>') + esc(inf.model || TT('未知')) + '</b></div>' +
          TT('<div><span>源卡容量</span><b>') + inf.source_gb + ' GB</b></div>' +
          TT('<div><span>刷机包大小</span><b>') + fmtSize(inf.size_bytes) + '</b></div>' +
          (inf.gzip ? TT('<div><span>解压后大小</span><b>') + fmtSize(inf.inner_size_bytes) + '</b></div>' : '') +
          TT('<div><span>制作时间</span><b>') + esc(inf.created_str) + '</b></div>' +
          TT('</div><div class="hint" style="margin-top:8px">点击「一键刷机」将计算刷机包 MD5 并显示确认信息。</div>');
      }
    }
  } catch(e){
    $('pkgInfo').innerHTML = TT('<div class="err">读取刷机包信息失败</div>');
  }
  updateAll();
}

/* ---------- load disks ---------- */
async function loadDisks(){
  try {
    const r = await fetchApi('/api/disks');
    const j = await r.json();
    if (!j.ok){ alert(TT('获取存储卡列表失败：') + (j.error || '')); return; }
    DISKS = j.disks || [];
    ADMIN = !!j.admin;
    const badge = $('adminBadge');
    if (ADMIN){ badge.className = 'badge ok'; badge.textContent = TT('● 管理员权限'); }
    else { badge.className = 'badge bad'; badge.textContent = TT('● 无管理员权限'); }
    $('adminBanner').classList.toggle('hidden', ADMIN);
    renderAll();
  } catch(e){
    $('adminBadge').className = 'badge bad';
    $('adminBadge').textContent = TT('● 连接服务失败');
  }
}

$('dstDisk').addEventListener('change', e => { SEL_DST = Number(e.target.value); renderAll(); });
$('pkgPath').addEventListener('input', () => { IMG_INFO = null; PKG_MD5 = ''; debouncePkgInfo(); });
$('refreshBtn').addEventListener('click', () => loadDisks());
$('elevateBtn').addEventListener('click', async () => {
  if (JOB && JOB.state === 'running'){ alert(TT('任务运行中，无法重启')); return; }
  const r = await fetchApi('/api/elevate', {method:'POST', headers:{'Content-Type':'application/json'}, body:'{}'});
  const j = await r.json();
  if (!j.ok) alert(j.error || TT('提权失败'));
});
$('exitBtn').addEventListener('click', async () => {
  if (JOB && JOB.state === 'running'){ alert(TT('任务运行中，请先完成或取消任务')); return; }
  if (!confirm(TT('确定退出 BananaMaker？'))) return;
  try { await fetchApi('/api/exit', {method:'POST', headers:{'Content-Type':'application/json'}, body:'{}'}); } catch(e){}
  document.body.innerHTML = TT('<div style="display:grid;place-items:center;height:100vh;font-family:sans-serif;color:#555">BananaMaker 已退出，可以关闭此页面。</div>');
});
$('pkgBrowse').addEventListener('click', async () => {
  const init = $('pkgPath').value.trim();
  const r = await fetchApi('/api/browse', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({mode:'open', initial: init})});
  const j = await r.json();
  if (j.ok && j.path){ $('pkgPath').value = j.path; fetchPkgInfo(); }
});

/* ---------- one-click flash: compute md5 then confirm ---------- */
$('flashStart').addEventListener('click', async () => {
  const path = $('pkgPath').value.trim();
  const d = diskByNo(SEL_DST);
  if (!path){ alert(TT('请先选择刷机包')); return; }
  if (!d){ alert(TT('请选择目标卡')); return; }
  if (JOB && JOB.state === 'running'){ alert(TT('刷机任务正在进行')); return; }
  BUSY = true;
  $('flashStart').innerHTML = TT('<span class="spin">◐</span> 计算 MD5…');
  updateAll();
  try {
    const r = await fetchApi('/api/md5?path=' + encodeURIComponent(path));
    const j = await r.json();
    if (!j.ok){ alert(TT('读取刷机包失败：') + (j.error || TT('未知错误'))); return; }
    PKG_MD5 = String(j.md5 || '').toLowerCase();
    openAuthModal(path, d);
  } catch(e){
    alert(TT('请求失败：') + e);
  } finally {
    BUSY = false;
    $('flashStart').textContent = TT('一键刷机');
    updateAll();
  }
});

function openAuthModal(path, d){
  $('authMd5').textContent = PKG_MD5 || '—';
  $('authFile').textContent = (IMG_INFO ? (IMG_INFO.mode_name + ' · ' + fmtSize(IMG_INFO.size_bytes) + ' · ') : '') + path;
  $('authSummary').innerHTML =
    TT('<div class="row"><span>目标卡（将被覆盖）</span><b>磁盘 ') + d.number + ' · ' + esc(d.model) + ' · ' + fmtSize(d.size) + '</b></div>' +
    TT('<div class="row"><span>刷机包</span><b>') + (IMG_INFO ? esc(IMG_INFO.mode_name) + ' · ' : '') + fmtSize(IMG_INFO ? IMG_INFO.size_bytes : 0) + '</b></div>';
  $('authWarn').textContent = TT('目标卡（磁盘 ') + d.number + TT('）上的所有分区和数据都将被永久清除，无法恢复！');
  $('authErr').classList.add('hidden');
  $('authErr').textContent = '';
  $('authOk').disabled = false;
  $('authModal').classList.remove('hidden');
  setTimeout(() => $('authOk').focus(), 60);
}

async function submitAuth(){
  const errEl = $('authErr');
  const path = $('pkgPath').value.trim();
  const d = diskByNo(SEL_DST);
  if (!d){ alert(TT('请选择目标卡')); return; }
  const btn = $('authOk');
  btn.disabled = true;
  errEl.classList.add('hidden');
  try {
    const r = await fetchApi('/api/start', {method:'POST', headers:{'Content-Type':'application/json'},
      body: JSON.stringify({path: path, dst: d.number, md5: PKG_MD5})});
    const j = await r.json();
    if (!j.ok){
      errEl.textContent = j.error || TT('无法开始刷机');
      errEl.classList.remove('hidden');
      btn.disabled = false;
      return;
    }
    $('authModal').classList.add('hidden');
    JOB = j.job;
    JOB_LOGS_LEN = -1;
    LAST_LOG_LEN = -1;
    openRunModal();
    pollJob();
  } catch(e){
    errEl.textContent = TT('请求失败：') + e;
    errEl.classList.remove('hidden');
    btn.disabled = false;
  }
}
$('authOk').addEventListener('click', submitAuth);
$('authCancel').addEventListener('click', () => $('authModal').classList.add('hidden'));

/* ---------- run modal ---------- */
function openRunModal(){
  $('runModal').classList.remove('hidden');
  $('runClose').disabled = true;
  $('runCancel').classList.remove('hidden');
  $('runCancel').disabled = false;
  $('runResult').className = 'result-banner';
  $('runResult').textContent = '';
  $('runIcon').className = 'dialog-icon run';
  $('runIcon').innerHTML = '<span class="spin">◐</span>';
  $('runPct').className = 'run-pct';
  $('runBarWrap').className = 'bar';
  $('runLog').innerHTML = '';
  $('runTitle').textContent = (JOB && JOB.title) || TT('正在刷机');
  $('runPhase').textContent = TT('准备中…');
  $('runPct').textContent = '0%';
  $('runBar').style.width = '0%';
}

function renderJob(job){
  if (!job) return;
  $('runTitle').textContent = job.title || TT('刷机');
  $('runPhase').textContent = job.phase || '';
  $('runPct').textContent = Math.round(job.percent || 0) + '%';
  $('runBar').style.width = Math.max(0, Math.min(100, job.percent || 0)) + '%';

  let sizeTxt = '', speedTxt = '', etaTxt = '';
  if (job.total > 0 && job.state === 'running'){
    sizeTxt = TT('已处理 <b>') + fmtSize(job.done) + '</b> / ' + fmtSize(job.total);
    if (job.speed > 0){
      speedTxt = TT('速度 <b>') + fmtSpeed(job.speed) + '</b>';
      etaTxt = TT('剩余约 <b>') + fmtEta(job.eta) + '</b>';
    }
  } else if (job.total > 0){
    sizeTxt = TT('数据量 <b>') + fmtSize(job.total) + '</b>';
  }
  $('runSize').innerHTML = sizeTxt;
  $('runSpeed').innerHTML = speedTxt;
  $('runEta').innerHTML = etaTxt;
  $('runElapsed').innerHTML = TT('用时 <b>') + fmtEta(job.elapsed) + '</b>';

  const logEl = $('runLog');
  const curLen = job.logs ? job.logs.length : 0;
  if (JOB_LOGS_LEN !== curLen || LAST_LOG_LEN < 0){
    JOB_LOGS_LEN = curLen;
    LAST_LOG_LEN = curLen;
    logEl.innerHTML = (job.logs || []).map(l => {
      const safe = esc(l);
      return /错误|Error|失败|failed|Failed/i.test(l) ? '<span class="errline">' + safe + '</span>' : safe;
    }).join('\n');
    logEl.scrollTop = logEl.scrollHeight;
  }

  if (job.state === 'done'){
    $('runIcon').className = 'dialog-icon ok';
    $('runIcon').innerHTML = '✓';
    $('runPct').className = 'run-pct ok';
    $('runBarWrap').className = 'bar done';
    $('runClose').disabled = false;
    $('runCancel').classList.add('hidden');
    const rb = $('runResult');
    rb.className = 'result-banner ok';
    let msg = TT('刷机完成！引导区已逐字节校验，目标卡可以直接插回掌机使用。');
    if (job.meta && job.meta.md5) msg += TT(' 刷机包 MD5：') + job.meta.md5;
    rb.textContent = msg;
  } else if (job.state === 'error' || job.state === 'cancelled'){
    const isErr = job.state === 'error';
    $('runIcon').className = 'dialog-icon err';
    $('runIcon').innerHTML = '✕';
    $('runPct').className = 'run-pct err';
    $('runBarWrap').className = 'bar err';
    $('runClose').disabled = false;
    $('runCancel').classList.add('hidden');
    const rb = $('runResult');
    rb.className = 'result-banner err';
    rb.textContent = isErr ? (TT('失败：') + (job.error || TT('未知错误'))) : TT('任务已取消。目标卡可能处于未完成状态，请重新刷机。');
  } else {
    $('runIcon').className = 'dialog-icon run';
    $('runIcon').innerHTML = '<span class="spin">◐</span>';
    $('runPct').className = 'run-pct';
    $('runBarWrap').className = 'bar';
    $('runClose').disabled = true;
    $('runCancel').classList.remove('hidden');
    $('runCancel').disabled = false;
  }
}

async function pollJob(){
  clearTimeout(POLL_TIMER);
  try {
    const r = await fetchApi('/api/job');
    const j = await r.json();
    if (j.job){
      JOB = j.job;
      if (!$('runModal').classList.contains('hidden')) renderJob(JOB);
      if (JOB.state === 'running'){ POLL_TIMER = setTimeout(pollJob, 350); return; }
      if (!$('runModal').classList.contains('hidden')) renderJob(JOB);
      loadDisks();
    }
  } catch(e){
    POLL_TIMER = setTimeout(pollJob, 800);
  }
}

$('runCancel').addEventListener('click', async () => {
  if (!JOB || JOB.state !== 'running') return;
  if (!confirm(TT('确定取消当前刷机？取消后目标卡可能处于未完成状态，需要重新刷机。'))) return;
  $('runCancel').disabled = true;
  try { await fetchApi('/api/job/cancel', {method:'POST', headers:{'Content-Type':'application/json'}, body:'{}'}); } catch(e){}
});
$('runClose').addEventListener('click', () => {
  $('runModal').classList.add('hidden');
  loadDisks();
  if ($('pkgPath').value.trim()) fetchPkgInfo();
});

/* init */
applyLang(false);
(async function(){
  try {
    const r = await fetchApi('/api/ping'); const j = await r.json();
    $('verLabel').textContent = 'v' + j.version;
    const fv = $('footVer'); if (fv) fv.textContent = 'v' + j.version;
  } catch(e){}
  await loadDisks();
  try {
    const r = await fetchApi('/api/job'); const j = await r.json();
    if (j.job){ JOB = j.job; openRunModal(); renderJob(JOB); pollJob(); }
  } catch(e){}
})();
</script>
</body>
</html>
"""


# --------------------------------------------------------------------------
# main
# --------------------------------------------------------------------------

def main():
    args = sys.argv[1:]
    no_browser = "--no-browser" in args
    port = DEFAULT_PORT

    # Single-instance check (unless explicitly testing with --no-browser)
    if not no_browser:
        try:
            with urllib.request.urlopen("http://127.0.0.1:%d/api/ping" % port, timeout=0.6) as r:
                data = json.loads(r.read().decode("utf-8"))
                if data.get("app") == APP_NAME:
                    webbrowser.open("http://127.0.0.1:%d/" % port)
                    return
        except Exception:
            pass

    server = None
    try:
        server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    except OSError:
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        port = server.server_address[1]
    server.daemon_threads = True
    url = "http://127.0.0.1:%d/" % port
    print("%s v%s running at %s (admin=%s)" % (APP_NAME, VERSION, url, is_admin()), flush=True)
    if not no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
