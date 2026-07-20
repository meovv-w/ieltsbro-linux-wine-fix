#!/usr/bin/env python3
"""修正雅思哥 3.3.1 在 Wine 下误算的 Electron 主窗口尺寸。"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import struct
import tempfile


ORIGINAL = b"height:t,width:e,minWidth:n,minHeight:i"


def parse_arguments():
    parser = argparse.ArgumentParser(
        description="等长修补雅思哥 app.asar 中的主窗口宽高计算，并更新 ASAR 完整性哈希。"
    )
    parser.add_argument("asar", type=Path, help="雅思哥 resources/app.asar 的路径")
    parser.add_argument("--width-cut", type=int, help="从 Wine 报告宽度中减去的逻辑像素")
    parser.add_argument("--height-cut", type=int, help="从 Wine 报告高度中减去的逻辑像素")
    parser.add_argument(
        "--restore",
        action="store_true",
        help="从 app.asar.pre-window-fix 恢复，不执行修补",
    )
    args = parser.parse_args()

    if not args.restore:
        if args.width_cut is None or args.height_cut is None:
            parser.error("修补时必须同时提供 --width-cut 和 --height-cut")
        for name, value in (
            ("--width-cut", args.width_cut),
            ("--height-cut", args.height_cut),
        ):
            if value < 0 or value > 9999:
                parser.error(f"{name} 必须是 0 到 9999 之间的整数")

    return args


def locate_main_entry(image):
    if len(image) < 16:
        raise ValueError("文件太短，不是有效的 ASAR")

    header_size = struct.unpack_from("<I", image, 4)[0]
    header_json_size = struct.unpack_from("<I", image, 12)[0]
    header_start = 16
    data_start = 8 + header_size
    header_end = header_start + header_json_size

    if not (header_start < header_end <= data_start <= len(image)):
        raise ValueError("ASAR 头长度无效")

    header = json.loads(bytes(image[header_start:header_end]).decode("utf-8"))
    entry = header["files"][".webpack"]["files"]["main"]["files"]["index.js"]
    main_start = data_start + int(entry["offset"])
    main_end = main_start + int(entry["size"])

    if not (data_start <= main_start < main_end <= len(image)):
        raise ValueError("ASAR 中的主进程文件范围无效")

    return data_start, entry, main_start, main_end


def restore(asar_path, backup_path):
    if not backup_path.is_file():
        raise FileNotFoundError(f"找不到备份：{backup_path}")
    shutil.copy2(backup_path, asar_path)
    print(f"已恢复原文件：{asar_path}")


def patch(asar_path, width_cut, height_cut):
    raw = asar_path.read_bytes()
    image = bytearray(raw)
    data_start, entry, main_start, main_end = locate_main_entry(image)
    main = bytes(image[main_start:main_end])

    replacement_text = f"height:t-{height_cut},width:e-{width_cut},minHeight:i"
    replacement = replacement_text.encode("ascii")
    if len(replacement) > len(ORIGINAL):
        raise ValueError("修正值过长，无法保持 ASAR 文件内偏移不变")
    replacement = replacement.ljust(len(ORIGINAL), b" ")

    original_count = main.count(ORIGINAL)
    if original_count == 0 and replacement in main:
        print("目标修补已经存在，无需重复执行")
        return
    if original_count != 1:
        raise ValueError(
            "没有唯一匹配到雅思哥 3.3.1 的窗口代码；请勿强行修改其他版本"
        )

    backup_path = asar_path.with_name(asar_path.name + ".pre-window-fix")
    if backup_path.exists():
        if backup_path.read_bytes() != raw:
            raise ValueError(
                "已有备份与当前未修补文件不同；软件可能已经更新，请先移走旧备份并重新确认版本"
            )
    else:
        backup_path.write_bytes(raw)
        shutil.copystat(asar_path, backup_path)

    patch_at = main_start + main.index(ORIGINAL)
    image[patch_at : patch_at + len(ORIGINAL)] = replacement

    new_main = bytes(image[main_start:main_end])
    new_hash = hashlib.sha256(new_main).hexdigest().encode("ascii")
    old_hash = entry["integrity"]["hash"].encode("ascii")

    header_region = bytes(image[16:data_start])
    hash_count = header_region.count(old_hash)
    if hash_count < 1:
        raise ValueError("ASAR 头中找不到原主进程完整性哈希")

    search_at = 16
    for _ in range(hash_count):
        hash_at = image.find(old_hash, search_at, data_start)
        if hash_at < 0:
            raise ValueError("更新 ASAR 完整性哈希时出现不一致")
        image[hash_at : hash_at + len(old_hash)] = new_hash
        search_at = hash_at + len(old_hash)

    original_mode = stat.S_IMODE(asar_path.stat().st_mode)
    temp_fd, temp_name = tempfile.mkstemp(
        prefix=asar_path.name + ".tmp-", dir=asar_path.parent
    )
    try:
        with os.fdopen(temp_fd, "wb") as temp_file:
            temp_file.write(image)
            temp_file.flush()
            os.fsync(temp_file.fileno())
        os.chmod(temp_name, original_mode)
        os.replace(temp_name, asar_path)
    except Exception:
        try:
            os.unlink(temp_name)
        except FileNotFoundError:
            pass
        raise

    print(f"修补完成：宽度减 {width_cut}，高度减 {height_cut}")
    print(f"原文件备份：{backup_path}")


def main():
    args = parse_arguments()
    asar_path = args.asar.expanduser().resolve()
    backup_path = asar_path.with_name(asar_path.name + ".pre-window-fix")

    if args.restore:
        restore(asar_path, backup_path)
    else:
        if not asar_path.is_file():
            raise FileNotFoundError(f"找不到 app.asar：{asar_path}")
        patch(asar_path, args.width_cut, args.height_cut)


if __name__ == "__main__":
    try:
        main()
    except (KeyError, OSError, ValueError, json.JSONDecodeError) as error:
        raise SystemExit(f"错误：{error}")
