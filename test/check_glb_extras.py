#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
在 GLB 文件的 JSON chunk 中搜索指定节点名称，检查是否有 extras（属性）。
GLB 格式: 12字节头 + chunk0(JSON) + chunk1(BIN)
"""
import struct
import sys

GLB_PATH = r"E:\PDMS\test\models\.rvm_intermediate\QVM-2026-8-10.glb"
TARGETS = ["31503-VQ0001", "315-TE-011281"]
CONTEXT = 500  # 找到后前后各取多少字节


def main():
    with open(GLB_PATH, "rb") as f:
        # GLB header: magic(4) + version(4) + length(4)
        magic = f.read(4)
        assert magic == b"glTF", f"Not a GLB file: {magic}"
        version, total_len = struct.unpack("<II", f.read(8))
        print(f"GLB version={version}, total_len={total_len}")

        # Chunk 0 (JSON)
        chunk_len, chunk_type = struct.unpack("<II", f.read(8))
        assert chunk_type == 0x4E4F534A, f"Expected JSON chunk, got {chunk_type:#x}"
        print(f"JSON chunk length: {chunk_len} ({chunk_len/1024/1024:.1f} MB)")

        # 读取 JSON chunk（可能很大，但我们需要搜索）
        json_data = f.read(chunk_len)

    json_str = json_data.decode("utf-8", errors="replace")
    print(f"JSON 解码完成，长度 {len(json_str)}")

    for target in TARGETS:
        print(f"\n=== 搜索 '{target}' ===")
        pos = 0
        found = 0
        while True:
            idx = json_str.find(target, pos)
            if idx == -1:
                break
            found += 1
            # 取上下文
            start = max(0, idx - 100)
            end = min(len(json_str), idx + CONTEXT)
            ctx = json_str[start:end]
            # 检查上下文中是否有 "extras"
            has_extras = '"extras"' in json_str[idx:idx + 2000]
            # 也检查前面（extras 可能在 name 之前）
            has_extras_before = '"extras"' in json_str[max(0, idx - 2000):idx]
            print(f"  找到 #{found} 位置={idx}, extras_after={has_extras}, extras_before={has_extras_before}")
            # 打印 name 附近
            name_start = json_str.rfind('"name"', max(0, idx - 200), idx)
            if name_start == -1:
                name_start = max(0, idx - 50)
            snippet = json_str[name_start:min(len(json_str), idx + 300)]
            print(f"    片段: ...{snippet[:400]}...")
            pos = idx + len(target)
            if found >= 3:
                break
        if found == 0:
            print("  未找到!")


if __name__ == "__main__":
    main()
