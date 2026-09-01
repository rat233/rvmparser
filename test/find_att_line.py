#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
模拟 ParserAtt.cpp 的行计数方式，定位 ATT 文件第 N 行附近内容。

ParserAtt 的逻辑：
  p = getEndOfLine(p, end)      # 跳过第 1 行（文件头）
  p = skipEndOfLine(p, end)     # 跳过行尾 \r\n
  for (ctx.line = 1; p < end; ctx.line++):
      ... 处理一行 ...
      p = skipEndOfLine(p, end) # 跳过行尾

所以 ctx.line == 物理上的第 2 行开始计为 line=1。
skipEndOfLine 会吞掉连续的 \r 和 \n，因此 CRLF 只算一个行终止。
"""
import sys

PATH = r"E:\PDMS\氯碱rvm\氯碱rvm\QVM-2026-8-10.ATT"
TARGET = 146435
WINDOW = 8  # 目标行前后各显示几行

def main():
    with open(PATH, "rb") as f:
        data = f.read()

    end = len(data)

    # 跳过文件头（第 1 行）
    p = 0
    while p < end and data[p] not in (0x0A, 0x0D):
        p += 1
    # skipEndOfLine
    while p < end and data[p] in (0x0A, 0x0D):
        p += 1

    # 现在 p 指向 line=1 的开头
    line_start = {}
    line_no = 1
    # 记录目标行附近的起始偏移
    lo = TARGET - WINDOW
    hi = TARGET + WINDOW

    while p < end:
        if lo <= line_no <= hi:
            line_start[line_no] = p
        # 找到本行结尾
        q = p
        while q < end and data[q] not in (0x0A, 0x0D):
            q += 1
        # skipEndOfLine
        while q < end and data[q] in (0x0A, 0x0D):
            q += 1
        p = q
        line_no += 1
        if line_no > hi:
            break

    total_lines = line_no - 1
    print(f"文件总逻辑行数（不含头行）: {total_lines}")
    print(f"目标行 {TARGET} 前后 {WINDOW} 行内容：\n")
    for ln in sorted(line_start):
        s = line_start[ln]
        # 找行尾
        e = s
        while e < end and data[e] not in (0x0A, 0x0D):
            e += 1
        text = data[s:e].decode("ascii", errors="replace")
        marker = " <== TARGET" if ln == TARGET else ""
        print(f"{ln:>8}: {text}{marker}")

if __name__ == "__main__":
    main()
