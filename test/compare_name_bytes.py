#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
对比 ATT 与 RVM 名称树中同一组名的原始字节，验证编码是否一致。
重点：含中文的名称（如 /31503-PD-TRIM-美标牌号）。
"""

ATT = r"E:\PDMS\氯碱rvm\氯碱rvm\QVM-2026-8-10.ATT"
TXT = None
import os, tempfile
TXT = os.path.join(tempfile.gettempdir(), "qvm_names.txt")


def find_line_with(path, marker, encoding=None):
    """返回包含 marker 的第一行的原始字节"""
    with open(path, "rb") as f:
        data = f.read()
    i = data.find(marker)
    if i == -1:
        return None, None
    ls = data.rfind(b"\n", 0, i) + 1
    le = data.find(b"\n", i)
    if le == -1:
        le = len(data)
    return data[ls:le].rstrip(b"\r"), i


def main():
    # ATT 中找 "NEW /31503-PD-TRIM-" 行
    with open(ATT, "rb") as f:
        att = f.read()
    marker = b"NEW /31503-PD-TRIM-"
    i = att.find(marker)
    ls = att.rfind(b"\n", 0, i) + 1
    le = att.find(b"\n", i)
    att_line = att[ls:le].rstrip(b"\r")
    att_name = att_line[4:]  # 去掉 "NEW "
    print(f"ATT 行: {att_line}")
    print(f"ATT 名称字节: {att_name.hex(' ')}")
    for enc in ("gbk", "utf-8"):
        try:
            print(f"  按 {enc} 解码: {att_name.decode(enc)}")
        except UnicodeDecodeError as e:
            print(f"  按 {enc} 解码失败: {e}")

    # RVM 名称树中找同一名称
    with open(TXT, "rb") as f:
        txt = f.read()
    # RVM dump 里组名独占一行（带缩进）
    j = txt.find(b"/31503-PD-TRIM-")
    ls2 = txt.rfind(b"\n", 0, j) + 1
    le2 = txt.find(b"\n", j)
    txt_line = txt[ls2:le2].rstrip(b"\r")
    txt_name = txt_line.strip()
    print(f"\nRVM dump 行: {txt_line}")
    print(f"RVM 名称字节: {txt_name.hex(' ')}")
    for enc in ("gbk", "utf-8"):
        try:
            print(f"  按 {enc} 解码: {txt_name.decode(enc)}")
        except UnicodeDecodeError as e:
            print(f"  按 {enc} 解码失败: {e}")

    print(f"\n字节完全一致: {att_name == txt_name}")

    # 尝试互相转码对比
    try:
        att_as_gbk = att_name.decode("gbk")
        print(f"ATT(gbk) -> utf8 字节: {att_as_gbk.encode('utf-8').hex(' ')}")
        print(f"与 RVM 字节一致: {att_as_gbk.encode('utf-8') == txt_name}")
    except Exception as e:
        print(f"转码对比失败: {e}")
    try:
        txt_as_utf8 = txt_name.decode("utf-8")
        print(f"RVM(utf8) -> gbk 字节: {txt_as_utf8.encode('gbk').hex(' ')}")
        print(f"与 ATT 字节一致: {txt_as_utf8.encode('gbk') == att_name}")
    except Exception as e:
        print(f"转码对比失败: {e}")


if __name__ == "__main__":
    main()
