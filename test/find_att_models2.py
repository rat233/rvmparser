#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
在 ATT 文件中定位指定名称的 NEW 行（直接字节搜索，快速），报告：
  - 所在行号、所属段（第几个 CADC 头之后）、该段 Element 与根 NEW
  - 该 NEW 行的缩进与完整行内容
"""
import sys

PATH = r"E:\PDMS\氯碱rvm\氯碱rvm\QVM-2026-8-10.ATT"
HDR = b"CADC_Attributes_File"
TARGETS = [b"NEW /31503-VQ0001", b"NEW /315-TE-011281",
           b"NEW /31503-PD", b"NEW /31501-PD"]


def main():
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

    def line_of(off):
        return data.count(b"\n", 0, off) + 1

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

    def seg_info(si):
        start = header_offs[si]
        stop = header_offs[si + 1] if si + 1 < len(header_offs) else end
        seg = data[start:stop]
        elem = None
        e = seg.find(b"Element:=")
        if e != -1:
            elem = seg[e + 9:e + 90].split(b"&")[0].strip()
        root_new = None
        p = 0
        while True:
            i = seg.find(b"\nNEW ", p)
            if i == -1:
                break
            eol = seg.find(b"\n", i + 1)
            nl = seg[i + 1:eol].strip()
            if nl != b"NEW Header Information":
                root_new = nl
                break
            p = i + 1
        return elem, root_new

    def line_bounds(off):
        ls = data.rfind(b"\n", 0, off) + 1
        le = data.find(b"\n", off)
        if le == -1:
            le = end
        return ls, le

    for t in TARGETS:
        print(f"\n=== '{t.decode()}' ===")
        offs = []
        p = 0
        while True:
            i = data.find(t, p)
            if i == -1:
                break
            offs.append(i)
            p = i + len(t)
        print(f"出现 {len(offs)} 次")
        for off in offs[:6]:
            ls, le = line_bounds(off)
            line = data[ls:le].rstrip(b"\r")
            indent = len(line) - len(line.lstrip(b" "))
            ln = line_of(off)
            si = seg_of(off)
            elem, root_new = seg_info(si)
            e_s = elem.decode("ascii", errors="replace") if elem else "?"
            r_s = root_new.decode("ascii", errors="replace") if root_new else "?"
            print(f"  行{ln} indent={indent} 段#{si} Element={e_s} 根NEW={r_s}")
            print(f"    行内容: {line.decode('ascii', errors='replace')}")


if __name__ == "__main__":
    main()
