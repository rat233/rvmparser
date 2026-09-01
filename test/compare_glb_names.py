#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
从 GLB 的 JSON chunk 提取所有节点名称（"name":"..."），
与 RVM 名称树（--output-txt 产物）对比，找出差异。
"""
import mmap
import struct
import re
import sys

GLB = sys.argv[1] if len(sys.argv) > 1 else r"E:\PDMS\test\models\spooler_test.glb"
TXT = sys.argv[2] if len(sys.argv) > 2 else r"E:\PDMS\test\models\spooler_names.txt"


def main():
    # 1. 提取 GLB 节点名
    glb_names = []
    with open(GLB, "rb") as f:
        mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        size = mm.size()
        assert mm[0:4] == b"glTF", "不是 GLB"
        chunk_len, chunk_type = struct.unpack("<II", mm[12:20])
        assert chunk_type == 0x4E4F534A, "第一个 chunk 不是 JSON"
        json_start = 20
        json_end = json_start + chunk_len
        json_data = mm[json_start:json_end]
        text = json_data.decode("utf-8", errors="replace")
        mm.close()

    # 匹配 "name":"..."（跳过 extras 里的 Name 属性）
    for m in re.finditer(r'"name"\s*:\s*"((?:[^"\\]|\\.)*)"', text):
        glb_names.append(m.group(1))
    print(f"GLB 节点总数: {len(glb_names)}")

    # 2. 提取 RVM 名称树中的组名（去掉 pgeos= 行和缩进）
    rvm_names = []
    with open(TXT, "r", encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s:
                continue
            if s.startswith(("File:", "Model:", "info:", "note:", "date:", "user:",
                             "encoding:", "project:", "name:")):
                continue
            if s.startswith("pgeos=") or s.startswith("fgrps="):
                continue
            rvm_names.append(s)
    print(f"RVM 组名总数: {len(rvm_names)}")

    # 3. 对比
    glb_set = set(glb_names)
    rvm_set = set(rvm_names)

    missing_in_glb = rvm_set - glb_set
    extra_in_glb = glb_set - rvm_set

    print(f"\nRVM 有但 GLB 缺失的名称 ({len(missing_in_glb)}):")
    for n in sorted(missing_in_glb):
        print(f"  - {n}")
    print(f"\nGLB 有但 RVM 没有的名称 ({len(extra_in_glb)}):")
    for n in sorted(extra_in_glb):
        print(f"  + {n}")

    # 计数对比
    from collections import Counter
    glb_cnt = Counter(glb_names)
    rvm_cnt = Counter(rvm_names)
    cnt_diff = []
    for n in rvm_set & glb_set:
        if glb_cnt[n] != rvm_cnt[n]:
            cnt_diff.append((n, rvm_cnt[n], glb_cnt[n]))
    print(f"\n出现次数不一致的名称 ({len(cnt_diff)}):")
    for n, rc, gc in cnt_diff[:20]:
        print(f"  {n}: RVM={rc} GLB={gc}")


if __name__ == "__main__":
    main()
