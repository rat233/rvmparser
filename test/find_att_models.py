#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
在 ATT 文件中定位指定名称的 NEW 行，报告：
  - 所在行号、所属段（第几个 CADC 头之后）
  - 该段的 Header Element 与根 NEW 名称
  - 该 NEW 的缩进深度（判断在段内的层级）
同时统计这些名称作为 NEW 出现的次数。
"""
import sys

PATH = r"E:\PDMS\氯碱rvm\氯碱rvm\QVM-2026-8-10.ATT"
HDR = b"CADC_Attributes_File"
TARGETS = [b"31503-VQ0001", b"315-TE-011281", b"/31503-PD", b"/31501-PD"]


def main():
    with open(PATH, "rb") as f:
        data = f.read()
    end = len(data)

    # 段边界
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
        # 返回段索引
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
        """段的 Element 与第一个非 Header-Information 的 NEW"""
        start = header_offs[si]
        stop = header_offs[si + 1] if si + 1 < len(header_offs) else end
        seg = data[start:stop]
        elem = None
        e = seg.find(b"Element:=")
        if e != -1:
            elem = seg[e + 9:e + 90].split(b"&")[0].strip()
        # 找根 NEW（跳过 NEW Header Information）
        root_new = None
        p = 0
        while True:
            i = seg.find(b"\nNEW ", p)
            if i == -1:
                break
            nl = seg[i + 1:seg.find(b"\n", i + 1)].strip()
            if nl != b"NEW Header Information":
                root_new = nl
                break
            p = i + 1
        return elem, root_new

    # 逐行扫描找 NEW 行
    print("逐行扫描 NEW 行...")
    hits = {t: [] for t in TARGETS}
    p = 0
    while p < end:
        nl = data.find(b"\n", p)
        if nl == -1:
            nl = end
        line = data[p:nl]
        s = line.lstrip(b" \t\r")
        if s.startswith(b"NEW "):
            name = s[4:].rstrip(b"\r")
            for t in TARGETS:
                if t in name:
                    indent = len(line) - len(line.lstrip(b" "))
                    hits[t].append((line_of(p), name, indent))
        p = nl + 1

    for t in TARGETS:
        hs = hits[t]
        print(f"\n=== '{t.decode()}' 作为 NEW 出现 {len(hs)} 次 ===")
        for ln, name, indent in hs[:10]:
            # 找该行偏移
            # 近似：用行号反查段
            print(f"  行{ln}: indent={indent} name={name.decode('ascii', errors='replace')}")

    # 对每个命中，给出段信息（用行号->偏移近似：重新定位）
    print("\n=== 段归属详情 ===")
    for t in TARGETS:
        for ln, name, indent in hits[t][:5]:
            # 定位行偏移
            off = -1
            cnt = 0
            q = 0
            while cnt < ln - 1:
                q = data.find(b"\n", q) + 1
                cnt += 1
            off = q
            si = seg_of(off)
            elem, root_new = seg_info(si)
            e_s = elem.decode("ascii", errors="replace") if elem else "?"
            r_s = root_new.decode("ascii", errors="replace") if root_new else "?"
            print(f"  '{t.decode()}' 行{ln} -> 段#{si} Element={e_s} 根NEW={r_s} (NEW缩进={indent})")


if __name__ == "__main__":
    main()
