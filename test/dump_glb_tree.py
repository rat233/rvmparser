#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
解析 GLB 的节点数组，还原树结构（用 children 索引），
打印名称树，便于确认模型名称层级是否与 RVM 树一致。
"""
import json
import mmap
import struct
import sys

GLB = sys.argv[1] if len(sys.argv) > 1 else r"E:\PDMS\test\models\spooler_test.glb"


def main():
    with open(GLB, "rb") as f:
        mm = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        chunk_len, chunk_type = struct.unpack("<II", mm[12:20])
        json_start = 20
        json_end = json_start + chunk_len
        text = mm[json_start:json_end].decode("utf-8", errors="replace")
        mm.close()

    doc = json.loads(text)
    nodes = doc.get("nodes", [])
    print(f"节点总数: {len(nodes)}")

    # 找根：不被任何 children 引用的节点
    referenced = set()
    for n in nodes:
        for c in n.get("children", []):
            referenced.add(c)
    roots = [i for i in range(len(nodes)) if i not in referenced]
    print(f"根节点: {roots}")

    def walk(idx, depth):
        n = nodes[idx]
        name = n.get("name", f"<node{idx}>")
        print("  " * depth + name)
        for c in n.get("children", []):
            walk(c, depth + 1)

    for r in roots:
        walk(r, 0)


if __name__ == "__main__":
    main()
