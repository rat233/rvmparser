#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
检查 GLB 中匿名节点（无 name）的内容：是否带 mesh、其 mesh 是分支直管段合并。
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
        text = mm[20:20 + chunk_len].decode("utf-8", errors="replace")
        mm.close()
    doc = json.loads(text)
    nodes = doc.get("nodes", [])

    named = 0
    unnamed = 0
    unnamed_with_mesh = 0
    unnamed_mesh_list = []
    for i, n in enumerate(nodes):
        if "name" in n:
            named += 1
        else:
            unnamed += 1
            if "mesh" in n:
                unnamed_with_mesh += 1
                unnamed_mesh_list.append((i, n.get("mesh")))

    print(f"有名称节点: {named}, 匿名节点: {unnamed}")
    print(f"匿名且带 mesh 的节点: {unnamed_with_mesh}")
    print(f"匿名节点 mesh 索引示例: {unnamed_mesh_list[:10]}")
    print(f"匿名节点 mesh 索引范围: "
          f"{min(m for _, m in unnamed_mesh_list) if unnamed_mesh_list else '-'} .. "
          f"{max(m for _, m in unnamed_mesh_list) if unnamed_mesh_list else '-'}")

    # 统计总 mesh 数（含 named 节点挂的 mesh）
    total_mesh = sum(1 for n in nodes if "mesh" in n)
    named_mesh = total_mesh - unnamed_with_mesh
    print(f"总 mesh 节点: {total_mesh}, 其中匿名节点占: {unnamed_with_mesh}, 命名节点占: {named_mesh}")


if __name__ == "__main__":
    main()
