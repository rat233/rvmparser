#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
给定一个 NEW 名称，找到它在 ATT 中的位置，然后向上回溯，
重建从段根到该 NEW 的完整嵌套路径（父链），用于对比两个模型的路径差异。
"""
import sys

PATH = r"E:\PDMS\氯碱rvm\氯碱rvm\QVM-2026-8-10.ATT"
HDR = b"CADC_Attributes_File"


def main():
    target = sys.argv[1].encode() if len(sys.argv) > 1 else b"NEW /31503-VQ0001"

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

    def seg_of(off):
        lo, hi = 0, len(header_offs) - 1
        r = 0
        while lo <= hi:
            mid = (lo + hi) // 2
            if header_offs[mid] <= off:
                r = mid
                lo = mid + 1
            else:
                hi = mid - 1
        return r

    # 找目标
    off = data.find(target)
    if off == -1:
        print(f"未找到 {target.decode()}")
        return
    print(f"目标 '{target.decode()}' 在偏移 {off}")
    si = seg_of(off)
    seg_start = header_offs[si]
    print(f"所属段#{si}, 段起始偏移 {seg_start}")

    # 解析段内 NEW/END，维护栈，找到目标时的栈路径
    seg = data[seg_start:off + 200]  # 解析到目标之后一点
    stack = []  # (indent, name)
    p = 0
    seglen = len(seg)
    target_found = False
    while p < seglen:
        nl = seg.find(b"\n", p)
        if nl == -1:
            nl = seglen
        line = seg[p:nl].rstrip(b"\r")
        s = line.lstrip(b" \t")
        indent = len(line) - len(line.lstrip(b" "))
        if s.startswith(b"NEW "):
            name = s[4:].decode("ascii", errors="replace")
            stack.append((indent, name))
            if target in line:
                target_found = True
        elif s == b"END":
            if stack:
                stack.pop()
        p = nl + 1
        if target_found:
            break

    print(f"\n从段根到目标的嵌套路径（{len(stack)} 层）:")
    for i, (ind, name) in enumerate(stack):
        marker = "  <== 目标" if i == len(stack) - 1 else ""
        print(f"  {'  ' * i}[{ind}] {name}{marker}")


if __name__ == "__main__":
    main()
