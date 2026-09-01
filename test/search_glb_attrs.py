#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
在原始（未 prune/dedup）GLB 的 JSON chunk 中流式搜索目标节点，
判断其是否带 extras（rvm-attributes）。用于区分：
  - 原始 GLB 就缺属性  -> rvmparser / ATT 问题
  - 原始 GLB 有属性    -> prune/dedup 后处理问题
使用 mmap，避免把 1.7GB 全部读入内存。
"""
import mmap
import struct
import sys

GLB_PATH = sys.argv[1] if len(sys.argv) > 1 else r"E:\PDMS\test\models\QVM-2026-8-10.glb"
TARGETS = [
    b'"name":"/31503-VQ0001"',
    b'"name":"/315-TE-011281"',
    b'"name":"/31503-PD"',
    b'"name":"/31501-PD"',
]
WINDOW = 4000  # 命中后向后取多少字节判断 extras


def main():
    with open(GLB_PATH, "rb") as f:
        mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        size = mm.size()
        print(f"文件: {GLB_PATH}  大小={size} ({size/1024/1024:.1f} MB)")

        magic = mm[0:4]
        assert magic == b"glTF", f"不是 GLB: {magic}"
        version, total_len = struct.unpack("<II", mm[4:12])
        chunk_len, chunk_type = struct.unpack("<II", mm[12:20])
        assert chunk_type == 0x4E4F534A, f"第一个 chunk 不是 JSON: {chunk_type:#x}"
        json_start = 20
        json_end = json_start + chunk_len
        print(f"GLB version={version}  JSON chunk=[{json_start}..{json_end}) "
              f"长度 {chunk_len} ({chunk_len/1024/1024:.1f} MB)")

        for t in TARGETS:
            print(f"\n=== 搜索 {t.decode()} ===")
            pos = json_start
            found = 0
            while True:
                idx = mm.find(t, pos, json_end)
                if idx == -1:
                    break
                found += 1
                # 取 name 之后的窗口
                after_start = idx + len(t)
                after_end = min(after_start + WINDOW, json_end)
                window = mm[after_start:after_end]
                has_extras = b'"extras"' in window
                has_rvm_att = b'"rvm-attributes"' in window
                # 找 name 之后第一个其它键，判断 extras 是否在其之前
                print(f"  命中#{found} @偏移{idx}: extras={has_extras} rvm-attributes={has_rvm_att}")
                # 打印紧随的一小段
                snippet = mm[after_start:after_start + 220].decode("utf-8", errors="replace")
                print(f"    后续片段: {snippet!r}")
                pos = idx + len(t)
                if found >= 3:
                    break
            if found == 0:
                print("  未找到该节点名")

        mm.close()


if __name__ == "__main__":
    main()
