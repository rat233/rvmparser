#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
流式扫描 ATT 文件结构：
1. 找出所有文件头行（CADC_Attributes_File）出现的位置 → 判断是否多段拼接
2. 模拟 ParserAtt 的 NEW/END 栈，报告首次栈下溢(多余 END)的位置
3. 统计每段的 NEW/END 数量
"""
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else r"E:\PDMS\氯碱rvm\氯碱rvm\QVM-2026-8-10.ATT"
CHUNK = 1 << 22  # 4MB

HEADER_MARK = b"CADC_Attributes_File"


def iter_lines(f):
    """产出 (line_no, bytes)，line_no 从 1 开始（含文件头行），行尾已剥离。"""
    buf = b""
    line_no = 1
    while True:
        chunk = f.read(CHUNK)
        if not chunk and not buf:
            return
        buf += chunk
        while True:
            i = buf.find(b"\n")
            j = buf.find(b"\r")
            if i == -1 and j == -1:
                if not chunk:
                    yield line_no, buf.rstrip(b"\r\n")
                    return
                break
            if i == -1:
                pos = j
            elif j == -1:
                pos = i
            else:
                pos = min(i, j)
            yield line_no, buf[:pos]
            line_no += 1
            # 跳过连续 \r\n（与 skipEndOfLine 一致）
            k = pos
            while k < len(buf) and buf[k] in (0x0A, 0x0D):
                k += 1
            buf = buf[k:]


def main():
    header_lines = []
    stack = 0
    first_underflow = None
    news = 0
    ends = 0
    # 每段统计: (start_line, news, ends)
    segments = []
    cur_seg_start = 1
    cur_news = 0
    cur_ends = 0
    last_line_no = 0

    with open(PATH, "rb") as f:
        for line_no, line in iter_lines(f):
            last_line_no = line_no
            stripped = line.strip()
            if HEADER_MARK in stripped:
                header_lines.append(line_no)
                if line_no != 1:
                    segments.append((cur_seg_start, line_no - 1, cur_news, cur_ends))
                    cur_seg_start = line_no
                    cur_news = 0
                    cur_ends = 0
                continue
            if stripped.startswith(b"NEW ") or stripped.startswith(b"NEW\t"):
                news += 1
                cur_news += 1
                stack += 1
            elif stripped == b"END" or stripped.startswith(b"END ") or stripped.startswith(b"END\t"):
                ends += 1
                cur_ends += 1
                stack -= 1
                if stack < 0 and first_underflow is None:
                    first_underflow = line_no
    segments.append((cur_seg_start, last_line_no, cur_news, cur_ends))

    print(f"总行数: {last_line_no}")
    print(f"文件头行出现位置（行号）: {header_lines}")
    print(f"NEW 总数: {news}, END 总数: {ends}, 差值: {news - ends}")
    print(f"首次栈下溢（多余 END）行号: {first_underflow}")
    print("\n各段统计 (起始行-结束行, NEW数, END数, 差值):")
    for s, e, n, d in segments:
        print(f"  [{s:>8} .. {e:>8}]  NEW={n:<8} END={d:<8} diff={n - d}")


if __name__ == "__main__":
    main()
