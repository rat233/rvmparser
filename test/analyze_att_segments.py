#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
深入诊断 ATT 文件结构问题：
  1. 提取每个 CADC 头之后 Header Information 块里的 Project/MDB/Element，
     判断 229 段是"同一导出重复"还是"不同 MDB/Element 的导出被拼接"。
  2. 统计 "NEW "/"END" 出现在行中（非行首）的次数 —— 判断是否有行合并/断裂。
  3. 对第一段做缩进感知栈模拟，找出嵌套结构首次失配的位置。
"""
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else r"E:\PDMS\氯碱rvm\氯碱rvm\QVM-2026-8-10.ATT"

HDR = b"CADC_Attributes_File"


def main():
    with open(PATH, "rb") as f:
        data = f.read()
    end = len(data)
    print(f"文件大小: {end} bytes")

    # ---- 1. 每个头后的 Header Information 内容 ----
    idx = 0
    headers = []
    while True:
        i = data.find(HDR, idx)
        if i == -1:
            break
        # 取该行及后续 4 行
        seg = data[i:i + 600]
        lines = seg.split(b"\n")[:5]
        headers.append((i, [l.rstrip(b"\r") for l in lines]))
        idx = i + len(HDR)

    print(f"\n共 {len(headers)} 个头。前 6 个与最后 3 个的头部块：")
    def show(off, ls):
        # 计算行号
        line_no = data.count(b"\n", 0, off) + 1
        print(f"  --- 字节偏移 {off} (约行 {line_no}) ---")
        for l in ls:
            print(f"    {l.decode('ascii', errors='replace')}")
    for off, ls in headers[:6]:
        show(off, ls)
    for off, ls in headers[-3:]:
        show(off, ls)

    # 统计各段的 Element 是否相同
    elem_count = {}
    for off, ls in headers:
        joined = b"\n".join(ls)
        e = joined.find(b"Element:=")
        if e != -1:
            elem = joined[e + 9:e + 60].split(b"&")[0].strip()
            elem_count[elem] = elem_count.get(elem, 0) + 1
    print(f"\n不同 Element 数量: {len(elem_count)}")
    top = sorted(elem_count.items(), key=lambda kv: -kv[1])[:10]
    for k, v in top:
        print(f"  {k.decode('ascii', errors='replace')}: {v} 次")

    # ---- 2. 行中 NEW/END（非行首）统计 ----
    # 行首 NEW：紧跟在 \n 或 \r\n 后（可有空白）
    mid_new = 0
    pos = 0
    while True:
        i = data.find(b"NEW ", pos)
        if i == -1:
            break
        # 判断是否行首（前面最近的换行符之后只有空白）
        j = i - 1
        is_bol = True
        while j >= 0 and data[j] in (32, 9):
            j -= 1
        if j >= 0 and data[j] not in (10, 13):
            is_bol = False
        if not is_bol:
            mid_new += 1
        pos = i + 4
    mid_end = 0
    pos = 0
    while True:
        i = data.find(b"END", pos)
        if i == -1:
            break
        j = i - 1
        is_bol = True
        while j >= 0 and data[j] in (32, 9):
            j -= 1
        if j >= 0 and data[j] not in (10, 13):
            is_bol = False
        if not is_bol:
            mid_end += 1
        pos = i + 3
    print(f"\n行中出现的 'NEW '（非行首）: {mid_new}")
    print(f"行中出现的 'END'（非行首）: {mid_end}  (含 &end& 分隔符，属正常)")

    # ---- 3. 第一段缩进感知模拟 ----
    NL, CR, SP, TAB = 10, 13, 32, 9

    def get_eol(p):
        while p < end and data[p] != NL and data[p] != CR:
            p += 1
        return p

    def skip_eol(p):
        while p < end and (data[p] == NL or data[p] == CR):
            p += 1
        return p

    p = get_eol(0)
    p = skip_eol(p)
    line = 1
    stack = []  # (name, indent)
    anomalies = []
    first_segment_end = headers[1][0] if len(headers) > 1 else end  # 第二个头的偏移

    while p < end and p < first_segment_end:
        q = p
        indent = 0
        while q < end and (data[q] == SP or data[q] == TAB):
            indent += 1
            q += 1
        eol = get_eol(q)

        is_new = (q + 3 < end and data[q] == 0x4E and data[q + 1] == 0x45
                  and data[q + 2] == 0x57 and (data[q + 3] == SP or data[q + 3] == TAB))
        is_end = (not is_new) and (q + 2 < end and data[q] == 0x45
                                   and data[q + 1] == 0x4E and data[q + 2] == 0x44)
        if is_new:
            name = data[q + 4:eol].strip()
            stack.append((name, indent, line))
        elif is_end:
            if stack:
                name, ind, ln = stack.pop()
                if ind != indent:
                    anomalies.append((line, f"END 缩进 {indent} != 对应 NEW 缩进 {ind} (NEW '{name[:40]}' @行{ln})"))
            else:
                anomalies.append((line, "END 时栈已空"))
        p = skip_eol(eol)
        line += 1
        if len(anomalies) >= 20:
            break

    print(f"\n第一段缩进失配异常（前 20 条）:")
    for ln, msg in anomalies:
        print(f"  行 {ln}: {msg}")
    if not anomalies:
        print("  无（第一段缩进结构自洽）")


if __name__ == "__main__":
    main()
