#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
解析 RVM 文件的 HEAD chunk，读取其中声明的 encoding 字段，
并确认 RVM 内字符串的实际编码。
RVM 为大端二进制：
  chunk header: 4x(0,0,0,id) + next_offset(u32be) + dunno(u32be)
  HEAD body: version(u32be) + info + note + date + user [+ encoding if version>=2]
  string: len(u32be, 以 4 字节为单位) + 4*len 字节(内部以 \0 截止)
"""
import struct
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else r"E:\PDMS\氯碱rvm\氯碱rvm\QVM-2026-8-10.Rvm"


def read_u32be(data, off):
    return struct.unpack(">I", data[off:off + 4])[0], off + 4


def read_string(data, off):
    ln, off = read_u32be(data, off)
    byte_len = 4 * ln
    chunk = data[off:off + byte_len]
    nz = chunk.find(b"\x00")
    s = chunk[:nz] if nz != -1 else chunk
    return s, off + byte_len


def main():
    with open(PATH, "rb") as f:
        # 只读前面一部分即可拿到 HEAD
        data = f.read(4096)

    # chunk header
    off = 0
    cid = b""
    for i in range(4):
        # bytes: 0,0,0,id
        cid += data[off + 3:off + 4]
        off += 4
    next_offset, off = read_u32be(data, off)
    dunno, off = read_u32be(data, off)
    print(f"首个 chunk id = {cid!r}, next_offset={next_offset:#x}, dunno={dunno:#x}")

    if cid != b"HEAD":
        print("首个 chunk 不是 HEAD，尝试继续...")

    version, off = read_u32be(data, off)
    print(f"HEAD version = {version}")

    info, off = read_string(data, off)
    note, off = read_string(data, off)
    date, off = read_string(data, off)
    user, off = read_string(data, off)
    print(f"info = {info!r}")
    print(f"note = {note!r}")
    print(f"date = {date!r}")
    print(f"user = {user!r}")

    if version >= 2:
        encoding, off = read_string(data, off)
        print(f"encoding = {encoding!r}")
        try:
            print(f"  -> 解码: {encoding.decode('ascii')}")
        except Exception as e:
            print(f"  -> 解码失败: {e}")
    else:
        print("version < 2, 无 encoding 字段")


if __name__ == "__main__":
    main()
