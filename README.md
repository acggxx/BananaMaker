# BananaMaker · 一键刷机

**中文** | [English](README.en.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Release](https://img.shields.io/github/v/release/acggxx/BananaMaker)](https://github.com/acggxx/BananaMaker/releases)

> 下载：到 [Releases](https://github.com/acggxx/BananaMaker/releases) 获取最新版 `BananaMaker.exe`（Windows x64 单文件，右键以管理员身份运行）。

BananaMaker 是基于 BananaClone 精简出来的 **一键刷机** 工具，只保留一个功能：把刷机包写入 TF 卡。
界面只有一个页面：选择刷机包 → 选择目标卡 → 点击「一键刷机」。界面支持 **中 / 英双语**：默认跟随浏览器语言，右上角 **English / 中文** 按钮可随时切换并记住选择（静态文案、确认框、进度日志与错误提示均跟随所选语言）。

## v1.1.1 新增功能

- **中英双语界面**：界面默认跟随浏览器语言，右上角 **English / 中文** 按钮可随时切换并记住选择。
- **运行时消息同步翻译**：确认框、包信息、阶段、进度日志与错误提示通过 `X-Banana-Lang` 由服务端翻译，长时间刷机任务的日志也会跟随所选语言。
- 新增英文文档 `README.en.md`，版本递进到 1.1.1。

## v1.1.0 新增功能

- 新增 `.img`、`.img.gz`、`.bnimg.gz` / `.gz` 格式支持（按解压后的魔数自动识别内部格式）。
- `.img` 一键刷机：写系统区 + 回读校验引导区 + 重建 GPT 让 `banana-data` 占满目标卡并格式化为 exFAT。
- 移除内置官方 MD5 白名单限制；仍显示刷机包 MD5，并在开始写入前二次复核。

支持的刷机包格式：

| 格式 | 说明 |
| --- | --- |
| `.bnimg` | BananaMaker / BananaClone 刷机包（精简 / 完整 / 旧版系统包） |
| `.img` | BananaOS 原始系统区镜像（GPT + boot + banana-root-a/b，如开源构建产出的 `banana-rgds-plus.img`） |
| `.img.gz` | 上述 `.img` 的 gzip 压缩包（如 `banana-rgds-plus.img.gz`） |
| `.bnimg.gz` / `.gz` | gzip 压缩的 `.bnimg` 或 `.img`（程序按解压后的魔数自动判断内部格式，不依赖扩展名） |

## 使用流程

1. 双击 `BananaMaker.exe`（已带管理员清单，UAC 确认即可），浏览器自动打开本地界面。
2. 选择刷机包（`.bnimg` / `.img` / `.img.gz` / `.gz`）：
   - `.bnimg` 显示包类型、源卡型号/容量、大小、制作时间；
   - `.img` / `.img.gz` 显示镜像大小（压缩包还显示压缩后大小）、数据区起始 LBA、镜像分区列表。
3. 选择要刷入的 TF 卡（只列出可移动磁盘，系统盘不会出现在列表里）。
4. 点击 **一键刷机**：
   - 程序先计算刷机包文件的整文件 MD5（`.gz` 按原始压缩包文件计算，与 `certutil -hashfile "包.img.gz" MD5` 一致），并弹出确认框：显示刷机包 MD5（唯一标识）、目标卡信息、清卡警告，核对无误后点击「开始刷机」；
   - 不再校验内置官方 MD5 白名单，任意有效刷机包都可以选择并刷入。
5. 刷机过程：
   - **`.bnimg`**：校验包内 SHA-256 → 清理目标卡 → 写入系统区 → 回读引导区前 16MB 逐字节校验 → 适配 GPT（数据分区占满目标卡剩余容量）→ 格式化 exFAT → 解包数据分区内容（精简包跳过 roms 里的游戏文件，保留空目录）。
   - **`.img`（原始系统区镜像）**：校验镜像 GPT / 引导程序（idbloader `RKNS` + u-boot FIT）→ 清理目标卡 → 写入镜像系统区（写入时屏蔽源 GPT，避免 Windows 中途挂载）→ 清除镜像末尾落在数据区位置的备份 GPT → 回读引导区前 16MB 逐字节校验 → 重建 GPT（新建 `banana-data` 分区从系统区末尾占满目标卡剩余容量）→ 刷新分区表 → 将 `banana-data` 格式化为空 exFAT（卷标 `BANANA`）→ 完成。
   - **`.gz`（gzip 压缩包）**：先流式解压到临时文件（优先放在压缩包同目录，结束/失败/取消后自动删除），再按解压后的内部格式（`.bnimg` 或 `.img`）执行上述流程；解压阶段在进度条中显示百分比。
6. 完成后显示「刷机完成！」并再次列出刷机包 MD5，TF 卡可直接插回掌机。

## 防篡改 / 防误刷设计

| 机制 | 说明 |
| --- | --- |
| 刷机包 MD5 展示 | 确认框显示整文件 MD5，请与发布者公布的值核对；不内置官方白名单，任意有效刷机包均可刷入 |
| 二次 MD5 比对 | 确认框里显示的 MD5 在真正开始写入前会重新计算一次，与确认时不一致则中止（防止确认后被替换） |
| 包内完整性 | `.bnimg` 写入前流式校验载荷/归档 SHA-256；`.img` 校验 GPT CRC 与引导程序特征；`.gz` 解压时由 gzip 自身校验 CRC32 与长度 |
| 引导区回读校验 | 写入完成后回读前 16MB（含 idbloader 与 u-boot FIT）逐字节比对；原始镜像写入时 GPT 主表区/磁盘签名不参与比对（随后重建为适配目标卡的 GPT） |
| 目标卡校验 | 只允许 USB/SD 外置存储卡；`.img` 还要求目标卡实际容量 ≥ 系统区载荷（读取设备真实容量，防虚标卡） |

> 分发方式：把 **刷机包 + 它的 MD5** 一起发给用户；用户在确认框里看到屏幕上的 MD5，与发布者（QQ群 1060476947）公布的 MD5 核对一致即可放心刷机。程序不再限制刷机包来源，但仍会校验镜像/包格式与完整性。

## 当前发行信息（v1.1.1 构建）

- 中英双语界面（含确认框、进度日志与错误提示），右上角按钮可随时切换
- 新增 `.img`、`.img.gz`、`.bnimg.gz` / `.gz` 格式支持（按解压后的魔数自动识别）
- `.img` 一键刷机：写系统区 + 逐字节校验引导区 + 自动新建/调整 `banana-data` 分区占满目标卡并格式化为 exFAT
- 已移除内置官方 MD5 白名单限制：任意有效刷机包都可以选择并刷入
- 刷机确认框继续显示刷机包 MD5，供与发布者公布的值核对
- 群提示：QQ群 1060476947

## 给用户的发行话术（示例）

```
【BananaMaker 一键刷机 v1.1.1】
刷机包：banana-rgds-plus.img.gz（151.3 MB，解压后 592.0 MB）
刷机包 MD5：xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
用法：解压 → 右键 BananaMaker.exe 以管理员身份运行 → 选刷机包（.bnimg / .img / .img.gz 都支持）→ 选 TF 卡 → 点「一键刷机」→
核对弹窗里的 MD5 与上面一致 → 点「开始刷机」→ 等待完成。
```

## 更换刷机包

已移除内置 MD5 白名单限制，不需要改源码、不需要重新打包，直接在界面选择新的 `.bnimg` / `.img` / `.img.gz` 即可。如需发布 MD5 供用户核对，可用 `certutil -hashfile "包.img.gz" MD5` 计算后随刷机包一起发布。

## 目录结构

```
BananaMaker/
├─ bananamaker.py       主程序（后端 + 内嵌前端页面，单文件）
├─ README.md / README.en.md  中 / 英文档
├─ LICENSE              MIT 许可
├─ build.bat            PyInstaller 打包脚本（--onefile --windowed --uac-admin）
├─ assets/icon.ico      程序图标（tools/make_icon.py 生成）
├─ tests/test_core.py   单元测试：GPT 适配/重建、bnimg 镜像头、原始 img 检查、gzip 包识别/解压、归档读写、MD5 展示/复核、双语翻译
└─ tools/make_icon.py   生成图标
```

## 技术细节

- 本地接口（仅监听 `127.0.0.1:47621`）：
  - `GET /api/ping`、`GET /api/disks`、`GET /api/job`
  - `GET /api/image_info?path=`（读取 `.bnimg` 头 / `.img` GPT 与引导特征 / `.gz` 内层头；gz 只解压头部用于识别）
  - `GET /api/md5?path=`（计算原文件整文件 MD5，返回 `md5` / `size` / `elapsed`，不做白名单拦截）
  - `POST /api/start {path,dst,md5}`（重新计算 MD5 并与确认值比对 → 按格式/是否 gzip 启动刷机线程）
  - `POST /api/job/cancel`、`POST /api/browse`、`POST /api/exit`、`POST /api/elevate`
  - 所有 JSON 接口接受 `X-Banana-Lang: en` 请求头返回英文消息（默认中文）
- `POST /api/start` 无论界面如何操作都会重新计算 MD5 并比对确认框里显示的 MD5，与确认时不一致则中止。
- `.img` 校验：GPT 必须含 `boot` 与至少一个 `banana-root*` 分区，64 扇区处有 `RKNS`、16384 扇区处有 `d00dfeed`（u-boot FIT）；数据区起始为现有 `banana-data` 或最大分区末尾 +1；镜像文件长度必须覆盖到数据区起始。
- `.img` 目标卡检查：目标卡剩余空间需至少容纳系统区 + 1MB 数据区；读取设备真实容量（IOCTL_DISK_GET_LENGTH_INFO）并要求 ≥ 系统区载荷。
- `.gz` 解压：`gzip` 流式解压到临时文件（优先压缩包同目录，其次系统临时目录），写卡前先校验原压缩包 MD5，解压完成后按内部魔数分发到 `.bnimg` 或 `.img` 流程；取消/失败/完成均自动清理临时文件。
- 计算 MD5 与 Windows `certutil -hashfile "包" MD5` 结果一致（不区分大小写）。
- 写入路径沿用 BananaClone 的可靠性改进：离线磁盘自动联机、读卡器瞬断/句柄失效时自动重开磁盘重试、写入错误带偏移与 WinError 定位；`.img` 写入时屏蔽源 GPT 主表区，避免 Windows 提前挂载卷导致句柄失效。
- 只列出 USB/SD/MMC 可移动磁盘；系统盘/引导盘不会出现在目标卡列表中。

## 测试

```bat
python -m unittest discover -s tests -v
```
