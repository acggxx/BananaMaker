# -*- coding: utf-8 -*-
"""Core logic tests for BananaMaker (no real disk access)."""
import gzip
import hashlib
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock
import uuid
import zlib

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import bananamaker as bm
bc = bm


def build_fake_gpt(source_last_usable=2000):
    num, esz, hsz = 128, 128, 92
    hdr = bytearray(512)
    hdr[0:8] = b"EFI PART"
    struct.pack_into("<I", hdr, 8, 0x10000)
    struct.pack_into("<I", hdr, 12, hsz)
    struct.pack_into("<Q", hdr, 24, 1)
    struct.pack_into("<Q", hdr, 32, source_last_usable + 34)
    struct.pack_into("<Q", hdr, 40, 34)
    struct.pack_into("<Q", hdr, 48, source_last_usable)
    hdr[56:72] = uuid.uuid4().bytes_le
    struct.pack_into("<Q", hdr, 72, 2)
    struct.pack_into("<I", hdr, 80, num)
    struct.pack_into("<I", hdr, 84, esz)
    ents = bytearray(num * esz)

    def add(i, first, last, name):
        e = bytearray(esz)
        e[0:16] = b"\x11" * 16
        struct.pack_into("<QQ", e, 32, first, last)
        e[56:56 + len(name) * 2] = name.encode("utf-16-le")
        ents[i * esz:(i + 1) * esz] = e

    add(0, 100, 199, "BANANA-BOOT")
    add(1, 200, 299, "banana-root-a")
    add(2, 300, 399, "banana-root-b")
    add(3, 400, source_last_usable, "banana-data")
    struct.pack_into("<I", hdr, 88, zlib.crc32(bytes(ents)) & 0xFFFFFFFF)
    struct.pack_into("<I", hdr, 16, 0)
    struct.pack_into("<I", hdr, 16, zlib.crc32(bytes(hdr[:hsz])) & 0xFFFFFFFF)

    memory = bytearray((source_last_usable + 34) * 512)
    memory[512:1024] = hdr
    memory[1024:1024 + len(ents)] = ents

    def reader(off, size):
        return bytes(memory[off:off + size])

    return hdr, ents, reader


def verify_header(hdr):
    hsz = struct.unpack_from("<I", hdr, 12)[0]
    stored = struct.unpack_from("<I", hdr, 16)[0]
    tmp = bytearray(hdr[:hsz])
    tmp[16:20] = b"\x00" * 4
    return (zlib.crc32(bytes(tmp)) & 0xFFFFFFFF) == stored, stored


class TestGpt(unittest.TestCase):
    def test_parse_and_adapt_system_to_smaller_card(self):
        _, _, reader = build_fake_gpt()
        gpt = bc.parse_gpt_reader(reader)
        self.assertEqual(len(gpt["parts"]), 4)
        idx = bc.find_part(gpt, "banana-data")
        self.assertEqual(idx, 3)
        target_total = 3000
        guid = uuid.uuid4().bytes_le
        ad = bc.adapt_gpt(gpt, target_total, guid, True, idx)
        self.assertEqual(ad["last_usable"], target_total - 34)
        self.assertEqual(ad["b_ent_lba"], target_total - 33)
        data_end = struct.unpack_from("<Q", ad["entries"], 3 * 128 + 40)[0]
        self.assertEqual(data_end, target_total - 34)
        self.assertEqual(struct.unpack_from("<Q", ad["entries"], 3 * 128 + 32)[0], 400)
        self.assertEqual(struct.unpack_from("<Q", ad["primary"], 24)[0], 1)
        self.assertEqual(struct.unpack_from("<Q", ad["primary"], 32)[0], target_total - 1)
        self.assertEqual(struct.unpack_from("<Q", ad["primary"], 48)[0], target_total - 34)
        self.assertEqual(struct.unpack_from("<I", ad["primary"], 88)[0],
                         zlib.crc32(ad["entries"][:128 * 128]) & 0xFFFFFFFF)
        ok, _ = verify_header(ad["primary"])
        self.assertTrue(ok, "primary header CRC invalid")
        ok, _ = verify_header(ad["backup"])
        self.assertTrue(ok, "backup header CRC invalid")
        self.assertEqual(struct.unpack_from("<Q", ad["backup"], 24)[0], target_total - 1)
        self.assertEqual(struct.unpack_from("<Q", ad["backup"], 32)[0], 1)
        self.assertEqual(struct.unpack_from("<Q", ad["backup"], 72)[0], target_total - 33)
        self.assertEqual(ad["primary"][56:72], guid)
        self.assertEqual(ad["backup"][56:72], guid)
        self.assertNotEqual(ad["backup"], ad["primary"])

    def test_adapt_full_extends_data_partition(self):
        _, _, reader = build_fake_gpt()
        gpt = bc.parse_gpt_reader(reader)
        idx = bc.find_part(gpt, "banana-data")
        target_total = 4000
        ad = bc.adapt_gpt(gpt, target_total, uuid.uuid4().bytes_le, True, idx)
        data_end = struct.unpack_from("<Q", ad["entries"], 3 * 128 + 40)[0]
        self.assertEqual(data_end, target_total - 34)

    def test_adapt_rejects_too_small_target(self):
        _, _, reader = build_fake_gpt()
        gpt = bc.parse_gpt_reader(reader)
        idx = bc.find_part(gpt, "banana-data")
        with self.assertRaises(RuntimeError):
            bc.adapt_gpt(gpt, 420, uuid.uuid4().bytes_le, True, idx)

    def test_entries_crc_detects_corruption(self):
        hdr, ents, reader = build_fake_gpt()
        bad = bytearray((2000 + 34) * 512)
        bad[512:1024] = hdr
        bad[1024:1024 + len(ents)] = ents
        bad[1024 + 200] ^= 0xFF

        def bad_reader(off, size):
            return bytes(bad[off:off + size])

        with self.assertRaises(RuntimeError):
            bc.parse_gpt_reader(bad_reader)


class TestImageHeader(unittest.TestCase):
    def test_roundtrip(self):
        tmp = tempfile.mktemp(suffix=".bnimg")
        try:
            payload = b"p" * (4 * 512)
            sha = hashlib.sha256(payload).digest()
            with open(tmp, "wb") as f:
                f.write(bc.pack_image_header(bc.MODE_FULL, 5000, 4, sha, 400, "RG DS Test"))
                f.write(payload)
            info = bc.read_image_header(tmp)
            self.assertEqual(info["mode"], bc.MODE_FULL)
            self.assertEqual(info["mode_name"], "完整刷机包")
            self.assertEqual(info["payload_sectors"], 4)
            self.assertEqual(info["sha256"], sha.hex())
            self.assertEqual(info["data_first_lba"], 400)
            self.assertEqual(info["model"], "RG DS Test")
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

    def test_rejects_wrong_magic(self):
        tmp = tempfile.mktemp(suffix=".bnimg")
        try:
            with open(tmp, "wb") as f:
                f.write(b"not an image" + b"\x00" * 5000)
            with self.assertRaises(RuntimeError):
                bc.read_image_header(tmp)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

    def test_rejects_truncated_payload(self):
        tmp = tempfile.mktemp(suffix=".bnimg")
        try:
            with open(tmp, "wb") as f:
                f.write(bc.pack_image_header(bc.MODE_SYSTEM, 5000, 10, b"\x00" * 32, 400, "x"))
                f.write(b"short")
            with self.assertRaises(RuntimeError):
                bc.read_image_header(tmp)
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)


class TestCompactImageHeader(unittest.TestCase):
    def test_roundtrip_with_archive(self):
        tmp = tempfile.mktemp(suffix=".bnimg")
        try:
            payload = b"s" * (2 * 512)
            archive = b"a" * 1234
            psha = hashlib.sha256(payload).digest()
            asha = hashlib.sha256(archive).digest()
            off = bc.HEADER_SIZE + len(payload)
            with open(tmp, "wb") as f:
                f.write(bc.pack_image_header(bc.MODE_COMPACT, 5000, 2, psha, 400, "RG DS",
                                             off, len(archive), asha))
                f.write(payload)
                f.write(archive)
            info = bc.read_image_header(tmp)
            self.assertEqual(info["mode"], bc.MODE_COMPACT)
            self.assertEqual(info["mode_name"], "精简刷机包")
            self.assertEqual(info["archive_offset"], off)
            self.assertEqual(info["archive_size"], len(archive))
            self.assertEqual(info["archive_sha256"], asha.hex())
            self.assertEqual(info["payload_bytes"], len(payload))
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)


def _subst(letter, target):
    subprocess.run(["subst", letter + ":", target], check=True, capture_output=True)


def _unsubst(letter):
    subprocess.run(["subst", letter + ":", "/D"], capture_output=True)


class TestArchive(unittest.TestCase):
    LETTERS = ("Q", "R")

    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="bnc_test_")
        self.src = os.path.join(self.base, "src")
        self.dst = os.path.join(self.base, "dst")
        os.makedirs(os.path.join(self.src, "banana"))
        os.makedirs(os.path.join(self.src, "saves"))
        os.makedirs(os.path.join(self.src, "roms", "gba"))
        os.makedirs(os.path.join(self.src, "roms", "nds", "empty_sub"))
        os.makedirs(os.path.join(self.src, "empty_folder"))
        os.makedirs(os.path.join(self.src, "System Volume Information"))
        with open(os.path.join(self.src, "banana", "settings.conf"), "w", encoding="utf-8") as f:
            f.write("language=zh_CN\n")
        with open(os.path.join(self.src, "saves", "save.sav"), "wb") as f:
            f.write(b"SAVEDATA" * 100)
        with open(os.path.join(self.src, "roms", "gba", "game.gba"), "wb") as f:
            f.write(b"ROM" * 5000)
        with open(os.path.join(self.src, "System Volume Information", "x"), "wb") as f:
            f.write(b"skip")
        os.makedirs(self.dst)
        self._sub = []
        try:
            _subst("Q", self.src)
            _subst("R", self.dst)
            self._sub = ["Q", "R"]
        except Exception:
            self.skipTest("subst not available")
        self.job = bc.Job("test", "test")

    def tearDown(self):
        for l in getattr(self, "_sub", []):
            _unsubst(l)
        if os.path.isdir(self.base):
            import shutil
            shutil.rmtree(self.base, ignore_errors=True)

    def test_scan_and_copy_filtered(self):
        scan = bc.scan_data_volume("Q")
        rels = {f[0] for f in scan["files"]}
        self.assertIn("banana\\settings.conf", rels)
        self.assertIn("saves\\save.sav", rels)
        self.assertFalse(any(r.lower().startswith("roms") for r in rels))
        self.assertEqual(scan["roms_files"], 1)
        self.assertEqual(scan["roms_bytes"], 15000)
        self.assertNotIn("System Volume Information\\x", rels)
        self.assertIn("roms\\gba", scan["dirs"])
        self.assertIn("roms\\nds\\empty_sub", scan["dirs"])
        self.assertIn("empty_folder", scan["dirs"])
        bc.copy_volume_filtered(self.job, "Q", "R", 0, 100)
        self.assertTrue(os.path.isfile(os.path.join(self.dst, "banana", "settings.conf")))
        self.assertEqual(open(os.path.join(self.dst, "saves", "save.sav"), "rb").read(), b"SAVEDATA" * 100)
        self.assertFalse(os.path.exists(os.path.join(self.dst, "roms", "gba", "game.gba")))
        self.assertTrue(os.path.isdir(os.path.join(self.dst, "roms", "gba")))
        self.assertTrue(os.path.isdir(os.path.join(self.dst, "roms", "nds", "empty_sub")))
        self.assertTrue(os.path.isdir(os.path.join(self.dst, "empty_folder")))

    def test_archive_roundtrip(self):
        arc = tempfile.mktemp(suffix=".arc")
        try:
            with open(arc, "wb") as f:
                sha, size, scan = bc.write_archive(self.job, "Q", f, 0, 100)
            self.assertGreater(size, 0)
            # restore into subst R (clear destination first)
            import shutil
            shutil.rmtree(self.dst, ignore_errors=True)
            os.makedirs(self.dst)
            n_files, n_dirs = bc.extract_archive(self.job, arc, 0, size, "R", 0, 100)
            self.assertEqual(n_files, 2)
            self.assertEqual(open(os.path.join(self.dst, "banana", "settings.conf"), encoding="utf-8").read(), "language=zh_CN\n")
            self.assertEqual(open(os.path.join(self.dst, "saves", "save.sav"), "rb").read(), b"SAVEDATA" * 100)
            self.assertFalse(os.path.exists(os.path.join(self.dst, "roms", "gba", "game.gba")))
            self.assertTrue(os.path.isdir(os.path.join(self.dst, "roms", "gba")))
            self.assertTrue(os.path.isdir(os.path.join(self.dst, "roms", "nds", "empty_sub")))
            self.assertTrue(os.path.isdir(os.path.join(self.dst, "empty_folder")))
        finally:
            if os.path.exists(arc):
                os.remove(arc)


class TestDiskpartErrors(unittest.TestCase):
    def test_benign_online_message_is_not_an_error(self):
        out = (
            "Microsoft DiskPart 版本 10.0.28000.1896\r\n"
            "磁盘 3 现在是所选磁盘。\r\n"
            "已成功清除磁盘属性。\r\n"
            "虚拟磁盘服务错误:\r\n"
            "该磁盘已联机。\r\n"
            "DiskPart 成功地清除了磁盘。\r\n"
        )
        self.assertFalse(bc._dp_has_error(out))

    def test_benign_english_message_is_not_an_error(self):
        out = "Virtual Disk Service error:\nThe disk is already online.\nDiskPart succeeded in cleaning the disk.\n"
        self.assertFalse(bc._dp_has_error(out))

    def test_real_errors_are_still_detected(self):
        self.assertTrue(bc._dp_has_error("虚拟磁盘服务错误:\r\n该磁盘受写保护。\r\n"))
        self.assertTrue(bc._dp_has_error("Virtual Disk Service error:\nThe disk is write-protected.\n"))
        self.assertTrue(bc._dp_has_error("拒绝访问。"))
        self.assertTrue(bc._dp_has_error("DiskPart 在处理错误时遇到错误。"))
        self.assertFalse(bc._dp_has_error("DiskPart 成功地清除了磁盘。"))


class TestIoErrorAnnotation(unittest.TestCase):
    class FakeJob:
        def __init__(self):
            self.cancel_event = threading.Event()
        def progress(self, **kw):
            pass
        def log(self, msg):
            pass

    def test_write_error_mentions_disk_offset_and_cause(self):
        job = self.FakeJob()
        with mock.patch.object(bc, "read_exact_at", return_value=b"x" * bc.CHUNK), \
             mock.patch.object(bc, "write_exact_at", side_effect=OSError(22, "参数错误")):
            with self.assertRaises(RuntimeError) as cm:
                bc.copy_with_progress(1, 2, bc.CHUNK * 3, job, 0, 100,
                                      src_label="源卡 3", dst_label="目标卡 1")
        msg = str(cm.exception)
        self.assertIn("写入目标卡 1 失败", msg)
        self.assertIn("参数错误", msg)
        self.assertIn("已写入 0.00", msg)

    def test_read_error_mentions_source(self):
        job = self.FakeJob()
        with mock.patch.object(bc, "read_exact_at", side_effect=OSError(5, "I/O 设备错误")):
            with self.assertRaises(RuntimeError) as cm:
                bc.copy_with_progress(1, 2, bc.CHUNK, job, 0, 100,
                                      src_label="源卡 3", dst_label="目标卡 1")
        self.assertIn("读取源卡 3 失败", str(cm.exception))


    def test_write_retry_reopens_disk(self):
        job = self.FakeJob()
        calls = {"n": 0}

        def fake_write(fd, off, data):
            calls["n"] += 1
            if calls["n"] == 1:
                raise OSError(9, "Bad file descriptor")

        reopened = []

        def fake_reopen(fd, n, write):
            reopened.append((fd, n, write))
            return 99

        with mock.patch.object(bc, "read_exact_at", return_value=b"y" * bc.CHUNK), \
             mock.patch.object(bc, "write_exact_at", side_effect=fake_write), \
             mock.patch.object(bc, "_reopen_disk", side_effect=fake_reopen):
            sfd, dfd = bc.copy_with_progress(1, 2, bc.CHUNK, job, 0, 100,
                                             dst_label="目标卡 3", dst_disk=3)
        self.assertEqual((sfd, dfd), (1, 99))
        self.assertEqual(reopened, [(2, 3, True)])
        self.assertEqual(calls["n"], 2)

    def test_persistent_write_error_is_reported_with_context(self):
        job = self.FakeJob()
        with mock.patch.object(bc, "read_exact_at", return_value=b"y" * bc.CHUNK), \
             mock.patch.object(bc, "write_exact_at", side_effect=OSError(9, "Bad file descriptor")), \
             mock.patch.object(bc, "_reopen_disk", return_value=99):
            with self.assertRaises(RuntimeError) as cm:
                bc.copy_with_progress(1, 2, bc.CHUNK, job, 0, 100,
                                      dst_label="目标卡 3", dst_disk=3)
        msg = str(cm.exception)
        self.assertIn("写入目标卡 3 失败", msg)
        self.assertIn("Bad file descriptor", msg)


class TestDiskState(unittest.TestCase):
    class FakeJob:
        def log(self, msg):
            pass

    def test_disk_attr_parses_get_disk_output(self):
        with mock.patch.object(bc, "run_powershell", return_value="1,0\r\n"):
            self.assertEqual(bc._disk_attr(3), (True, False))
        with mock.patch.object(bc, "run_powershell", return_value="0,1\n"):
            self.assertEqual(bc._disk_attr(3), (False, True))
        with mock.patch.object(bc, "run_powershell", side_effect=RuntimeError("x")):
            self.assertEqual(bc._disk_attr(3), (None, None))

    def test_ensure_online_raises_when_still_offline(self):
        with mock.patch.object(bc, "_disk_attr", return_value=(True, False)), \
             mock.patch.object(bc, "_diskpart", return_value="虚拟磁盘服务错误:\r\n找不到对象。\r\n"), \
             mock.patch.object(bc, "run_powershell", side_effect=RuntimeError("denied")), \
             mock.patch.object(bc.time, "sleep", return_value=None):
            with self.assertRaises(RuntimeError) as cm:
                bc._ensure_disk_online(2, self.FakeJob())
        self.assertIn("脱机", str(cm.exception))


def write_fake_raw_image(path, with_data=False, total_sectors=21000):
    """Write a sparse raw system-region image (592MB-style GPT, no/with data)."""
    num, esz, hsz = 128, 128, 92
    hdr = bytearray(512)
    hdr[0:8] = b"EFI PART"
    struct.pack_into("<I", hdr, 8, 0x10000)
    struct.pack_into("<I", hdr, 12, hsz)
    struct.pack_into("<Q", hdr, 24, 1)
    struct.pack_into("<Q", hdr, 32, total_sectors - 1)
    struct.pack_into("<Q", hdr, 40, 34)
    struct.pack_into("<Q", hdr, 48, total_sectors - 34)
    hdr[56:72] = uuid.uuid4().bytes_le
    struct.pack_into("<Q", hdr, 72, 2)
    struct.pack_into("<I", hdr, 80, num)
    struct.pack_into("<I", hdr, 84, esz)
    ents = bytearray(num * esz)

    def add(i, first, last, name):
        e = bytearray(esz)
        e[0:16] = b"\x11" * 16
        struct.pack_into("<QQ", e, 32, first, last)
        e[56:56 + len(name) * 2] = name.encode("utf-16-le")
        ents[i * esz:(i + 1) * esz] = e

    add(0, 100, 20099, "boot")
    add(1, 20100, 20300, "banana-root-a")
    add(2, 20301, 20500, "banana-root-b")
    if with_data:
        add(3, 20501, 20900, "banana-data")
    struct.pack_into("<I", hdr, 88, zlib.crc32(bytes(ents)) & 0xFFFFFFFF)
    struct.pack_into("<I", hdr, 16, 0)
    struct.pack_into("<I", hdr, 16, zlib.crc32(bytes(hdr[:hsz])) & 0xFFFFFFFF)
    with open(path, "wb") as f:
        f.truncate(total_sectors * 512)
        f.seek(512)
        f.write(hdr)
        f.seek(1024)
        f.write(ents)
        f.seek(64 * 512)
        f.write(b"RKNS")
        f.seek(16384 * 512)
        f.write(b"\xd0\x0d\xfe\xed")
    return path


class TestRawAndGzip(unittest.TestCase):
    class FakeJob:
        def __init__(self):
            self.cancel_event = threading.Event()
            self.logs = []
            self.progress_calls = []

        def log(self, msg):
            self.logs.append(msg)

        def progress(self, **kw):
            self.progress_calls.append(kw)

    def setUp(self):
        self.base = tempfile.mkdtemp(prefix="bm_raw_test_")

    def tearDown(self):
        shutil.rmtree(self.base, ignore_errors=True)

    def _raw(self, name="sys.img", **kw):
        return write_fake_raw_image(os.path.join(self.base, name), **kw)

    def test_read_package_info_raw_img(self):
        p = self._raw()
        info = bm.read_package_info(p)
        self.assertEqual(info["kind"], "raw")
        self.assertFalse(info["gzip"])
        self.assertIn(".img", info["mode_name"])
        self.assertEqual(info["data_first_lba"], 20501)
        self.assertEqual(info["payload_sectors"], 20501)
        self.assertEqual(info["payload_bytes"], 20501 * 512)
        self.assertEqual([x["name"] for x in info["partitions"]],
                         ["boot", "banana-root-a", "banana-root-b"])
        self.assertEqual(info["inner_size_bytes"], 21000 * 512)
        r = bm.api_image_info(p)
        self.assertTrue(r["ok"])
        self.assertEqual(r["info"]["kind"], "raw")
        self.assertIn("created_str", r["info"])

    def test_raw_img_requires_bootloader_and_roots(self):
        p = self._raw()
        with open(p, "r+b") as f:
            f.seek(64 * 512)
            f.write(b"XXXX")
        with self.assertRaises(RuntimeError) as cm:
            bm.read_package_info(p)
        self.assertIn("引导程序", str(cm.exception))
        p2 = os.path.join(self.base, "tiny.img")
        with open(p2, "wb") as f:
            f.write(b"\x00" * 4096)
        with self.assertRaises(RuntimeError):
            bm.inspect_raw_image(p2)

    def test_raw_img_with_existing_data_partition(self):
        p = self._raw("full.img", with_data=True)
        info = bm.read_package_info(p)
        self.assertEqual(info["kind"], "raw")
        self.assertEqual(info["data_first_lba"], 20501)
        self.assertEqual([x["name"] for x in info["partitions"]][-1], "banana-data")

    def test_gzip_raw_img_package(self):
        p = self._raw()
        with open(p, "rb") as f:
            raw = f.read()
        gz = os.path.join(self.base, "sys.img.gz")
        with open(gz, "wb") as f:
            f.write(gzip.compress(raw, compresslevel=1))
        info = bm.read_package_info(gz)
        self.assertEqual(info["kind"], "raw")
        self.assertTrue(info["gzip"])
        self.assertIn(".img.gz", info["mode_name"])
        self.assertEqual(info["inner_size_bytes"], len(raw))
        self.assertEqual(info["size_bytes"], os.path.getsize(gz))
        self.assertEqual(info["payload_bytes"], 20501 * 512)
        # .gz extension (inner type detected by magic) also works
        gz2 = os.path.join(self.base, "sys.gz")
        shutil.copyfile(gz, gz2)
        info2 = bm.read_package_info(gz2)
        self.assertEqual(info2["kind"], "raw")
        self.assertTrue(info2["gzip"])

    def test_gzip_bnimg_package(self):
        tmp_bn = os.path.join(self.base, "pkg.bnimg")
        payload = b"p" * (4 * 512)
        with open(tmp_bn, "wb") as f:
            f.write(bm.pack_image_header(bm.MODE_FULL, 5000, 4,
                                         hashlib.sha256(payload).digest(), 400, "RG DS"))
            f.write(payload)
        gz = os.path.join(self.base, "pkg.bnimg.gz")
        with open(tmp_bn, "rb") as fi, open(gz, "wb") as fo:
            fo.write(gzip.compress(fi.read(), compresslevel=1))
        info = bm.read_package_info(gz)
        self.assertEqual(info["kind"], "bnimg")
        self.assertTrue(info["gzip"])
        self.assertIn("gzip", info["mode_name"])
        self.assertEqual(info["payload_bytes"], 4 * 512)
        self.assertEqual(info["data_first_lba"], 400)
        self.assertEqual(info["source_total"], 5000)

    def test_invalid_gzip_rejected(self):
        p = os.path.join(self.base, "bad.img.gz")
        with open(p, "wb") as f:
            f.write(b"\x1f\x8b" + b"not really gzip" * 10)
        with self.assertRaises(RuntimeError):
            bm.read_package_info(p)

    def test_build_repair_gpt_creates_and_resizes_data(self):
        p = self._raw()
        raw = bm.inspect_raw_image(p)
        ad = bm.build_repair_gpt(raw["gpt"], 30000, uuid.uuid4().bytes_le, 20501)
        self.assertTrue(ad["data_created"])
        self.assertEqual(ad["data_part_no"], 4)
        self.assertEqual(ad["last_usable"], 30000 - 34)
        ok, _ = verify_header(ad["primary"])
        self.assertTrue(ok)
        ok, _ = verify_header(ad["backup"])
        self.assertTrue(ok)
        slot = 3 * 128
        self.assertEqual(ad["entries"][slot + 56:slot + 56 + 22].decode("utf-16-le"), "banana-data")
        self.assertEqual(struct.unpack_from("<QQ", ad["entries"], slot + 32), (20501, 30000 - 34))
        # existing banana-data is resized, not duplicated
        p2 = self._raw("full.img", with_data=True)
        raw2 = bm.inspect_raw_image(p2)
        ad2 = bm.build_repair_gpt(raw2["gpt"], 30000, uuid.uuid4().bytes_le, 20501)
        self.assertFalse(ad2["data_created"])
        self.assertEqual(ad2["data_part_no"], 4)
        self.assertEqual(struct.unpack_from("<Q", ad2["entries"], slot + 40)[0], 30000 - 34)
        with self.assertRaises(RuntimeError):
            bm.build_repair_gpt(raw["gpt"], 22000, uuid.uuid4().bytes_le, 20501)

    def test_mask_primary_gpt_and_verify_skip(self):
        data = bytearray(range(256)) * 100   # 25600 bytes
        masked = bm._mask_primary_gpt(0, bytes(data))
        self.assertEqual(masked[440:444], bytes(data[440:444]))
        self.assertEqual(masked[444:512], bytes(data[444:512]))
        self.assertEqual(masked[512:34 * 512], b"\x00" * (34 * 512 - 512))
        self.assertEqual(masked[34 * 512:], bytes(data[34 * 512:]))
        self.assertEqual(bm._mask_primary_gpt(34 * 512, b"abc"), b"abc")
        # verification ignores GPT area + MBR signature when skip_gpt=True
        job = self.FakeJob()
        a = bytes(48 * 512)
        b = bytearray(a)
        b[440] ^= 0xFF
        b[600] ^= 0xFF
        with mock.patch.object(bm, "read_exact_at", return_value=bytes(b)):
            bm.verify_region_bytes(job, a, 5, "引导区", skip_gpt=True)
        b[40 * 512] ^= 0xFF
        with mock.patch.object(bm, "read_exact_at", return_value=bytes(b)):
            with self.assertRaises(RuntimeError) as cm:
                bm.verify_region_bytes(job, a, 5, "引导区", skip_gpt=True)
        self.assertIn("0x%x" % (40 * 512), str(cm.exception))

    def test_decompress_gzip_package(self):
        raw = os.urandom(100_000)
        src = os.path.join(self.base, "x.img.gz")
        with open(src, "wb") as f:
            f.write(gzip.compress(raw))
        job = self.FakeJob()
        out = bm._decompress_gzip_package(job, src, 0, 10, spool_dir=self.base)
        try:
            with open(out, "rb") as f:
                self.assertEqual(f.read(), raw)
            self.assertTrue(any("解压" in str(c.get("phase")) for c in job.progress_calls))
        finally:
            os.remove(out)
        bad = os.path.join(self.base, "bad.gz")
        with open(bad, "wb") as f:
            data = bytearray(gzip.compress(raw))
            data[-6] ^= 0xFF     # corrupt CRC trailer
            f.write(data)
        with self.assertRaises(RuntimeError):
            bm._decompress_gzip_package(job, bad, 0, 10, spool_dir=self.base)

    def test_op_gzip_package_dispatches_raw_and_cleans_temp(self):
        raw_path = self._raw()
        with open(raw_path, "rb") as f:
            raw = f.read()
        gz = os.path.join(self.base, "sys.img.gz")
        with open(gz, "wb") as f:
            f.write(gzip.compress(raw, compresslevel=1))
        seen = {}

        def fake_raw(job, tmp, dst):
            seen["tmp"] = tmp
            with open(tmp, "rb") as f:
                seen["content"] = f.read()
            seen["pct_map"] = job.pct_map
            return {"ok": True}

        job = bm.Job("test", "t")
        with mock.patch.object(bm, "is_admin", return_value=True), \
             mock.patch.object(bm, "op_raw_image", side_effect=fake_raw):
            res = bm.op_gzip_package(job, gz, {"number": 2, "size": 0})
        self.assertEqual(res, {"ok": True})
        self.assertEqual(seen["content"], raw)
        self.assertEqual(seen["pct_map"], (10.0, 100.0))
        self.assertFalse(os.path.exists(seen["tmp"]))

    def test_op_raw_image_resulting_gpt_parses_and_fills_card(self):
        raw_path = self._raw()
        card = os.path.join(self.base, "card2.bin")
        open(card, "wb").close()
        dst_total = 30000

        def fake_open_disk(n, write):
            return os.open(card, os.O_RDWR | getattr(os, "O_BINARY", 0))

        fmt_calls = []
        job = self.FakeJob()
        with mock.patch.object(bm, "is_admin", return_value=True), \
             mock.patch.object(bm, "_raw_capacity", return_value=None), \
             mock.patch.object(bm, "wipe_target", return_value=None), \
             mock.patch.object(bm, "open_disk", side_effect=fake_open_disk), \
             mock.patch.object(bm, "rescan_disk", return_value=None), \
             mock.patch.object(bm, "format_data_partition",
                               side_effect=lambda n, part, j: fmt_calls.append((n, part))):
            res = bm.op_raw_image(job, raw_path, {"number": 2, "size": dst_total * 512})
        self.assertEqual(res["target_disk"], 2)
        self.assertEqual(fmt_calls, [(2, 4)])
        with open(card, "rb") as f:
            data = f.read()
        self.assertEqual(len(data), dst_total * 512)
        self.assertEqual(data[64 * 512:64 * 512 + 4], b"RKNS")
        self.assertEqual(data[16384 * 512:16384 * 512 + 4], b"\xd0\x0d\xfe\xed")
        self.assertTrue(any("逐字节校验一致" in x for x in job.logs))
        fd = os.open(card, os.O_RDONLY | getattr(os, "O_BINARY", 0))
        try:
            gpt = bm.parse_gpt_disk(fd)
        finally:
            os.close(fd)
        names = [p["name"] for p in gpt["parts"]]
        self.assertEqual(names, ["boot", "banana-root-a", "banana-root-b", "banana-data"])
        data_part = gpt["parts"][3]
        self.assertEqual(data_part["first_lba"], 20501)
        self.assertEqual(data_part["last_lba"], dst_total - 34)
        # data start area cleared (stale backup GPT removed)
        self.assertEqual(data[20501 * 512:20501 * 512 + 64 * 512], b"\x00" * (64 * 512))


class TestMd5(unittest.TestCase):
    def test_md5_of_file(self):
        p = os.path.join(tempfile.gettempdir(), "bm_md5_test.bin")
        data = b"banana" * 100000
        with open(p, "wb") as f:
            f.write(data)
        try:
            self.assertEqual(bm.file_md5(p), hashlib.md5(data).hexdigest())
            # cache must notice the modified file
            with open(p, "ab") as f:
                f.write(b"x")
            self.assertEqual(bm.file_md5(p), hashlib.md5(data + b"x").hexdigest())
            self.assertEqual(bm.api_md5(p)["md5"], hashlib.md5(data + b"x").hexdigest())
        finally:
            os.remove(p)

    def test_start_no_longer_rejects_unofficial_package_by_md5(self):
        p = os.path.join(tempfile.gettempdir(), "bm_pkg_test.bin")
        with open(p, "wb") as f:
            f.write(b"x" * 5000)
        try:
            real = bm.file_md5(p)
            with mock.patch.object(bm, "is_admin", return_value=True), \
                 mock.patch.object(bm, "list_disks", return_value=[]), \
                 mock.patch.object(bm, "read_package_info", side_effect=RuntimeError("STOP_AFTER_MD5")):
                # a non-whitelisted package passes the MD5 step and reaches header parsing
                res = bm.api_start({"path": p, "dst": 1, "md5": real})
            self.assertFalse(res["ok"])
            self.assertEqual(res["error"], "STOP_AFTER_MD5")
            self.assertNotIn("MD5 校验失败", res["error"])
        finally:
            os.remove(p)

    def test_start_rejects_md5_changed_after_confirmation(self):
        p = os.path.join(tempfile.gettempdir(), "bm_pkg_test2.bin")
        with open(p, "wb") as f:
            f.write(b"x" * 5000)
        try:
            with mock.patch.object(bm, "is_admin", return_value=True):
                res = bm.api_start({"path": p, "dst": 1, "md5": "deadbeef"})
                res2 = bm.api_start({"path": p, "dst": 1, "md5": ""})
            self.assertFalse(res["ok"])
            self.assertIn("MD5 与确认时不一致", res["error"])
            self.assertIn("deadbeef", res["error"])
            self.assertFalse(res2["ok"])
            self.assertIn("MD5 与确认时不一致", res2["error"])
        finally:
            os.remove(p)

    def test_api_md5_returns_digest_without_whitelist(self):
        p = os.path.join(tempfile.gettempdir(), "bm_pkg_test3.bin")
        with open(p, "wb") as f:
            f.write(b"y" * 100)
        try:
            r = bm.api_md5(p)
            self.assertTrue(r["ok"])
            self.assertEqual(r["md5"], hashlib.md5(b"y" * 100).hexdigest())
            self.assertEqual(r["size"], 100)
            for key in ("match", "matched", "expected", "official"):
                self.assertNotIn(key, r)
        finally:
            os.remove(p)

    def test_no_official_md5_whitelist_and_version(self):
        self.assertFalse(hasattr(bm, "OFFICIAL_PACKAGES"))
        self.assertFalse(hasattr(bm, "EXPECTED_MD5"))
        self.assertFalse(hasattr(bm, "official_name_for"))
        self.assertEqual(bm.VERSION, "1.1.1")


class TestI18n(unittest.TestCase):
    def test_version_and_bilingual_ui(self):
        self.assertEqual(bm.VERSION, "1.1.1")
        html = bm.HTML_PAGE
        self.assertIn('id="langBtn"', html)
        self.assertIn("const EN_TEXT =", html)
        self.assertIn("data-en=", html)
        self.assertIn("X-Banana-Lang", html)
        self.assertIn("v1.1.1", html)
        self.assertNotIn("@@", html)
        self.assertTrue(os.path.isfile(os.path.join(os.path.dirname(bm.__file__), "README.en.md")))

    def test_exact_messages_translate_to_english(self):
        cases = {
            "准备中": "Preparing",
            "请先选择刷机包": "Select a package first",
            "一键刷机 · 精简刷机包": "One-click flash · Compact package",
            "刷机包 MD5：abc": "Package MD5: abc",
            "目标卡上的所有分区和数据都将被永久清除！":
                "All partitions and data on the target card will be permanently erased!",
            "系统区镜像（.img）": "System image (.img)",
        }
        for zh, en in cases.items():
            self.assertEqual(bm._en_msg(zh), en, zh)
            self.assertEqual(bm._tr(zh, "zh"), zh)
            self.assertEqual(bm._tr(zh, "en"), en)

    def test_dynamic_messages_translate_with_values(self):
        cases = {
            "目标卡 2 处于只读状态，正在清除只读属性…": "Target card 2 is read-only",
            "已清除目标卡 3 的分区表": "Cleaned the partition table of target card 3",
            "数据分区已格式化为 exFAT（卷标 BANANA），占满剩余空间": "Data partition formatted as exFAT (label BANANA)",
            "不是有效的 gzip 压缩包：bad.gz": "Not a valid gzip archive: bad.gz",
            "镜像中未找到完整引导程序（idbloader：存在，u-boot FIT：缺失）":
                "idbloader: present, u-boot FIT: missing",
            "刷机包 MD5 与确认时不一致，文件可能已被替换或修改，已中止。\n确认时 MD5：aaa\n当前文件 MD5：bbb":
                "Confirmed MD5: aaa",
        }
        for zh, needle in cases.items():
            self.assertIn(needle, bm._en_msg(zh), zh)
            self.assertNotRegex(bm._en_msg(zh), r"[\u4e00-\u9fff]", zh)

    def test_job_snapshot_translates_title_phase_logs_and_error(self):
        job = bm.Job("flash", "一键刷机 · 完整刷机包")
        job.log("正在解压刷机包（gzip）50%")
        job.log("引导区前 16.0 MB 已逐字节校验一致")
        job.error = "刷机包文件不存在"
        zh = job.snapshot("zh")
        en = job.snapshot("en")
        self.assertEqual(zh["title"], "一键刷机 · 完整刷机包")
        self.assertEqual(zh["phase"], "准备中")
        self.assertIn("One-click flash · Full package", en["title"])
        self.assertEqual(en["phase"], "Preparing")
        self.assertIn("Decompressing package (gzip) 50%", en["logs"][0])
        self.assertIn("Boot area first 16.0 MB verified byte-for-byte", en["logs"][1])
        self.assertEqual(en["error"], "Package file does not exist")

    def test_localize_api_error_and_package_info(self):
        res = bm._localize({"ok": False, "error": "需要管理员权限"}, "en")
        self.assertEqual(res["error"], "Administrator rights required")
        res = bm._localize({"ok": True, "info": {"mode_name": "系统区镜像（.img）"}}, "en")
        self.assertEqual(res["info"]["mode_name"], "System image (.img)")
        self.assertEqual(bm._localize({"error": "错误"}, "zh")["error"], "错误")

    def test_no_chinese_in_translated_runtime_messages(self):
        samples = [
            "无法以写入方式打开磁盘 3：拒绝访问。请确认以管理员身份运行，并关闭 DiskGenius、资源管理器窗口等占用该卡的软件。",
            "写入引导区失败（偏移 1.234 GB，已写入 1.00 / 2.00 GB）：拒绝访问\n可能原因：目标卡实际容量小于标称值（虚标/扩容卡）、卡已损坏，或读卡器/USB 松动。请更换目标卡或读卡器后重试。",
            "不是有效的系统区镜像（文件只有 1.0 MB，至少需要 16.0 MB）",
            "镜像文件不完整：系统区需要 592.0 MB，镜像只有 100.0 MB",
            "gzip 刷机包：pkg.img.gz（151.3 MB），先解压到临时文件再刷写",
            "错误：刷机包文件不存在",
        ]
        for msg in samples:
            self.assertNotRegex(bm._en_msg(msg), r"[\u4e00-\u9fff]", msg)


if __name__ == "__main__":
    unittest.main(verbosity=2)
