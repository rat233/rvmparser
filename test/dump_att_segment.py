#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
提取 ATT 中某个段的 NEW/END 骨架（带缩进），用于对比不同段的结构。
用法: python dump_att_segment.py <段索引> [最大行数]
"""
import sys

PATH = r"E:\PDMS\氯碱rvm\氯碱rvm\QVM-2026-8-10.ATT"
HDR = b"CADC_Attributes_File"


def main():
    seg_idx = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    max_lines = int(sys.argv[2]) if len(sys.argv) > 2 else 80

    with open(PATH, "rb") as f:
        data = f.read()
    end = len(data)

    header_offs = []
    idx = 0
    while True:
        i = data.find(HDR, idx)
        if i == -1:
            break
        header_offs.append(i)
        idx = i + len(HDR)

    start = header_offs[seg_idx]
    stop = header_offs[seg_idx + 1] if seg_idx + 1 < len(header_offs) else end
    seg = data[start:stop]
    print(f"=== 段#{seg_idx}  字节[{start}..{stop})  共{stop-start}字节 ===")

    count = 0
    p = 0
    seglen = len(seg)
    while p < seglen and count < max_lines:
        nl = seg.find(b"\n", p)
        if nl == -1:
            nl = seglen
        line = seg[p:nl].rstrip(b"\r")
        s = line.lstrip(b" \t")
        indent = len(line) - len(line.lstrip(b" "))
        if s.startswith(b"NEW ") or s == b"END" or s.startswith(b"END"):
            tag = s.split(b" ")[0]
            if tag == b"NEW":
                print(f"{indent:3d}  NEW {s[4:].decode('ascii', errors='replace')}")
            else:
                print(f"{indent:3d}  END")
            count += 1
        elif b":=" in s:
            # 属性行，只显示 key
            key = s.split(b":=")[0].strip()
            print(f"{indent:3d}    att {key.decode('ascii', errors='replace')}")
            count += 1
        p = nl + 1


if __name__ == "__main__":
    main()
