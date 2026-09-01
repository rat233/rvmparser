#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
一次性读入 ATT 文件，单遍精确模拟 ParserAtt.cpp 的行扫描与 NEW/END 栈，
回答三个问题：
  1. 文件里有几个 CADC_Attributes_File 头？分别在哪些行？（判断是否多段拼接）
  2. 纯按 NEW/END 记号模拟栈，首次下溢（END 多于 NEW）发生在哪一行？
     —— 若能复现 146435，则说明文件本身 NEW/END 就不配对（损坏/截断）。
     —— 若不能复现，则下溢是解析器对拼接文件头/特殊行的误判导致。
  3. 每个头之间的段落，NEW/END 各自数量与差值。
行号语义与解析器一致：跳过第一个文件头行后，从 line=1 计数；
skipEndOfLine 将连续的 \\r\\n 视为一个行终止。
"""
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else r"E:\PDMS\氯碱rvm\氯碱rvm\QVM-2026-8-10.ATT"

NEW = b"NEW"
END = b"END"
HDR = b"CADC_Attributes_File"


def main():
    with open(PATH, "rb") as f:
        data = f.read()
    end = len(data)
    print(f"文件大小: {end} bytes ({end/1024/1024:.1f} MB)")

    NL = 10  # \n
    CR = 13  # \r
    SP = 32
    TAB = 9

    def get_eol(p):
        while p < end and data[p] != NL and data[p] != CR:
            p += 1
        return p

    def skip_eol(p):
        while p < end and (data[p] == NL or data[p] == CR):
            p += 1
        return p

    # 跳过第一个文件头行（与 parseAtt 一致）
    p = get_eol(0)
    p = skip_eol(p)

    line = 1
    stack = 0
    news_total = 0
    ends_total = 0
    first_underflow = None
    underflow_count = 0
    headers = []          # (line, stack_before, news_so_far, ends_so_far)
    max_stack = 0

    # 段落统计：记录每个头出现时的累计
    while p < end:
        # parseIndentation
        q = p
        while q < end and (data[q] == SP or data[q] == TAB):
            q += 1
        eol = get_eol(q)

        # 头检测（用于判断拼接）
        if data[q:q + len(HDR)] == HDR:
            headers.append((line, stack, news_total, ends_total))

        # matchNew / matchEnd（与 C++ 完全一致的判定顺序与条件）
        is_new = (q + 3 < end and data[q] == 0x4E and data[q + 1] == 0x45
                  and data[q + 2] == 0x57 and (data[q + 3] == SP or data[q + 3] == TAB))
        is_end = (not is_new) and (q + 2 < end and data[q] == 0x45
                                   and data[q + 1] == 0x4E and data[q + 2] == 0x44)

        if is_new:
            news_total += 1
            stack += 1
            if stack > max_stack:
                max_stack = stack
        elif is_end:
            ends_total += 1
            if stack == 0:
                underflow_count += 1
                if first_underflow is None:
                    first_underflow = line
            else:
                stack -= 1

        p = skip_eol(eol)
        line += 1

    total_lines = line - 1
    print(f"逻辑行数(不含首个头行): {total_lines}")
    print(f"NEW 总数: {news_total}")
    print(f"END 总数: {ends_total}")
    print(f"NEW-END 差值: {news_total - ends_total}")
    print(f"模拟栈最终深度: {stack}  (正常应为 0)")
    print(f"模拟栈最大深度: {max_stack}")
    print(f"首次栈下溢行号: {first_underflow}  (下溢总次数: {underflow_count})")
    print()
    print(f"检测到 {len(headers)} 个 CADC 头（含后续拼接头）:")
    for i, (ln, st, n, e) in enumerate(headers):
        print(f"  头#{i}: 行 {ln}, 到达时栈深={st}, 累计 NEW={n}, END={e}")

    # 段落差值
    print()
    print("相邻头之间的 NEW/END 差值（判断各段是否自平衡）:")
    bounds = [ (ln, n, e) for (ln, st, n, e) in headers ]
    # 段 i: 从 headers[i] 行到 headers[i+1] 行之前
    prev_n = prev_e = 0
    prev_ln = 1
    for i, (ln, n, e) in enumerate(bounds):
        if i == 0:
            # 第一个头在循环里出现意味着它是第二个文件头（第一个已被跳过）
            seg_n = n - 0
            seg_e = e - 0
            print(f"  段[开头 .. 行{ln-1}]（第一个导出）: NEW={seg_n}, END={seg_e}, diff={seg_n-seg_e}")
        else:
            seg_n = n - bounds[i-1][1]
            seg_e = e - bounds[i-1][2]
            print(f"  段[行{bounds[i-1][0]} .. 行{ln-1}]: NEW={seg_n}, END={seg_e}, diff={seg_n-seg_e}")
    # 最后一段
    if bounds:
        seg_n = news_total - bounds[-1][1]
        seg_e = ends_total - bounds[-1][2]
        print(f"  段[行{bounds[-1][0]} .. 文件末尾]: NEW={seg_n}, END={seg_e}, diff={seg_n-seg_e}")


if __name__ == "__main__":
    main()
