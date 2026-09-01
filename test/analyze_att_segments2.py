#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
第三轮诊断：
  1. 229 个拼接段各自的 NEW/END 差值分布
  2. 第一段尾部（下一个头之前 30 行）与第二段头部结构
  3. 最后一段在 Header Information 块之后还有多少 NEW（判断文件尾部是否截断）
  4. 每段"尾部孤立 END"模式：段末尾连续 END 行的缩进阶梯
"""
import sys

PATH = sys.argv[1] if len(sys.argv) > 1 else r"E:\PDMS\氯碱rvm\氯碱rvm\QVM-2026-8-10.ATT"
HDR = b"CADC_Attributes_File"


def main():
    with open(PATH, "rb") as f:
        data = f.read()
    end = len(data)

    # 头偏移列表
    offs = []
    idx = 0
    while True:
        i = data.find(HDR, idx)
        if i == -1:
            break
        offs.append(i)
        idx = i + len(HDR)
    print(f"头数量: {len(offs)}")

    def line_of(off):
        return data.count(b"\n", 0, off) + 1

    def count_tokens(a, b):
        """统计 [a,b) 内行首 NEW/END（与解析器同规则）"""
        news = ends = 0
        p = a
        while p < b:
            # 行首
            q = p
            while q < b and data[q] in (32, 9):
                q += 1
            eol = q
            while eol < b and data[eol] not in (10, 13):
                eol += 1
            if q + 3 < end and data[q] == 0x4E and data[q+1] == 0x45 and data[q+2] == 0x57 and data[q+3] in (32, 9):
                news += 1
            elif q + 2 < end and data[q] == 0x45 and data[q+1] == 0x4E and data[q+2] == 0x44:
                ends += 1
            # skip eol
            p = eol
            while p < b and data[p] in (10, 13):
                p += 1
        return news, ends

    # 段边界：段0 = [0, offs[1])，段k = [offs[k], offs[k+1])，最后段 = [offs[-1], end)
    bounds = [0] + offs[1:] + [end]
    diffs = []
    for k in range(len(bounds) - 1):
        a, b = bounds[k], bounds[k + 1]
        n, e = count_tokens(a, b)
        diffs.append((k, a, b, n, e, n - e))

    # 分布
    from collections import Counter
    dist = Counter(d for *_, d in diffs)
    print(f"\n各段 NEW-END 差值分布: {dict(sorted(dist.items()))}")
    bad = [x for x in diffs if x[5] != 0]
    print(f"非平衡段数量: {len(bad)} / {len(diffs)}")
    print("前 10 个非平衡段:")
    for k, a, b, n, e, d in bad[:10]:
        print(f"  段{k}: 行{line_of(a)}..{line_of(b)-1} NEW={n} END={e} diff={d}")

    # 第一段尾部 20 行
    def show_lines(off_a, off_b, label):
        seg = data[off_a:off_b]
        ls = seg.split(b"\n")
        print(f"\n{label}:")
        for l in ls:
            t = l.rstrip(b"\r").decode("ascii", errors="replace")
            print(f"  | {t}")

    tail_a = offs[1] - 800 if offs[1] > 800 else 0
    show_lines(tail_a, offs[1], "第一段尾部（第二个头之前 ~800 字节）")
    show_lines(offs[1], offs[1] + 800, "第二段开头 800 字节")

    # 最后一段：头块之后的 NEW 数
    last = offs[-1]
    n, e = count_tokens(last, end)
    print(f"\n最后一段: 行{line_of(last)}..EOF, NEW={n}, END={e}, diff={n-e}")
    show_lines(last, min(end, last + 400), "最后一段开头 400 字节")
    show_lines(max(last, end - 400), end, "文件末尾 400 字节")


if __name__ == "__main__":
    main()
