# BALANCED_SPLIT_PLAN.md — rvmparser 均衡分割改动规格

> 目标：新增 `--output-gltf-split-count=N` 参数，配合已有 `--output-gltf-split-level=L`，
> 将分割层级的各子树按**几何权重**（顶点数）做 LPT 贪心装箱，输出 N 个大小均衡的 GLB 文件
> + 一份 `split.json` 清单（记录每个子树归属哪个文件、原始顺序）。
>
> 动机：现有 `--output-gltf-split-level` 按固定层级逐子树输出，文件大小差异可达 4 万倍
> （HYP 实测：547 文件，最大 185MB / 最小 4.3KB）。均衡分割保证每个 part 的 JSON chunk
> 均低于 V8 字符串上限（~512MB），且文件大小在同一数量级内。

状态：均衡分割与 `--output-gltf-separate-cylinders` 均已实现。对于 PDMS 管道，生产
转换使用 `--output-gltf-merge-geos=true` + `--output-gltf-separate-cylinders=true`；
分割只负责文件归属，不改变 `SITE > ZONE > PIPE > BRAN > 元件` 层级，也不把管件
内部的 Cylinder 误拆为直管段。

对于 PDMS 管道模型，分割与几何组织是两个独立维度。生产转换推荐同时使用：

```
--output-gltf-merge-geos=true
--output-gltf-separate-cylinders=true
--output-gltf-split-level=<L>
--output-gltf-split-count=4
```

`separate-cylinders` 只改变 BRAN 直属直管段与管件子层级内图元的输出方式；
`split-level` / `split-count` 只改变子树的文件归属。分割不会把管件内部的 Cylinder
误拆成直管段，也不会改变 `SITE > ZONE > PIPE > BRAN > 元件` 的层级。

---

## 1. 新增命令行参数

```
--output-gltf-split-count=<uint>
```

- 默认值 `0`（关闭均衡分割，行为与现在完全一致）。
- 必须与 `--output-gltf-split-level=<L>` 联用（`L > 0`）。
- 若 `split-count > 1` 且 `split-level == 0`，报错退出。
- 若分割层子树数量 < split-count，自动缩减 split-count 并打印告警。

## 2. 算法

### 2.1 预扫描权重

在 `exportGLTF()` 主循环之前，对 store 做一次递归遍历：

```
countWeight(node, depth):
  weight = 0
  if node.kind == Group:
    for geo in node.group.geometries:
      if geo.triangulation: weight += geo.triangulation.vertices_n
      else: weight += 2  // Line 等无 triangulation 的计小常数
  for child in node.children:
    weight += countWeight(child, depth + 1)
  return weight
```

从 `store->getFirstRoot()` 开始，深度 0。
当 `depth == splitLevel - 1` 时，该节点的每个 child 即为一个**分割子树**：
- 记录 `subtreeIndex`（按原始遍历顺序，从 0 递增）
- 记录 `subtreeWeight[subtreeIndex] = countWeight(child, depth + 1)`
- 记录 `subtreeName[subtreeIndex]`（child 的 group.name，用于 split.json）

### 2.2 LPT 贪心装箱

```
// 子树按 weight 降序排列
sortedIndices = argsort(subtreeWeight, descending)
binWeight[0..N-1] = 0
subtreeBin[0..numSubtrees-1] = 0

for idx in sortedIndices:
  lightestBin = argmin(binWeight)
  subtreeBin[idx] = lightestBin
  binWeight[lightestBin] += subtreeWeight[idx]
```

- N = split-count（可能已缩减）。
- 结果：`subtreeBin[i]` = 子树 i 归属的文件编号。
- 文件内输出顺序仍按原始层级顺序（贪心只决定归属，不改变遍历顺序）。

### 2.3 输出

对每个 part `p` in `0..N-1`：
- 设置 `ctx.split.choose = p`（复用现有 split 写出循环）
- 但门控条件从 `ctx.split.index == ctx.split.choose` 改为 `subtreeBin[ctx.split.index] == ctx.split.choose`
- 输出文件命名不变：`{stem}{p}{suffix}`（如 `part0.glb`、`part1.glb`…）

全部 part 写完后，额外输出 `{stem}.split.json`：

```json
{
  "partCount": 4,
  "splitLevel": 3,
  "weightMetric": "vertices",
  "parts": [
    {
      "file": "part0.glb",
      "weight": 233146,
      "subtrees": ["/S2101A-PD", "/S2101B-PD", "..."]
    },
    ...
  ],
  "globalOrder": ["/S2101A-PD", "/S2101A-FE", "/S2102B-SP", "..."]
}
```

- `globalOrder`：所有子树名称按**原始层级遍历顺序**排列（客户端据此重组层级树）。
- `parts[].subtrees`：该 part 包含的子树名称列表（原始顺序）。
- `parts[].weight`：该 part 的总几何权重。

## 3. 需修改的文件

### 3.1 `src/main.cpp`

1. **printHelp()**：在 `--output-gltf-split-level` 说明之后添加：
   ```
   --output-gltf-split-count=<uint>  When used together with --output-gltf-split-level,
                                     distribute the subtrees at the split level into N files
                                     using balanced bin-packing by geometry weight (vertex count),
                                     instead of one file per subtree. Also writes a {stem}.split.json
                                     manifest. Default value is 0 (disabled, one file per subtree).
   ```

2. **参数解析**（在 `--output-gltf-split-level` 分支之后）：
   ```cpp
   else if (key == "--output-gltf-split-count") {
     output_gltf_split_count = std::stoul(val);
     continue;
   }
   ```
   并在变量声明区添加 `size_t output_gltf_split_count = 0;`

3. **exportGLTF 调用处**：传入新参数（见 3.3 签名变更）。

### 3.2 `src/Common.h`

修改 `exportGLTF` 声明，末尾追加 `size_t splitCount`：

```cpp
bool exportGLTF(Store* store, Logger logger, const char* path,
                size_t splitLevel, size_t splitCount,
                bool rotateZToY, bool centerModel,
                bool includeAttributes, bool mergeGeometries,
                bool separateCylinders);
```

### 3.3 `src/ExportGLTF.cpp`

#### 3.3.1 Context 结构体扩展

在 `struct Context` 的 `split` 子结构之后添加：

```cpp
// ── 均衡分割状态 ──
size_t splitCount = 0;                    // 目标文件数（0=禁用）
std::vector<size_t> subtreeBin;           // subtreeBin[i] = 子树 i 归属的 part 编号
std::vector<uint64_t> subtreeWeight;      // 每个子树的几何权重
std::vector<std::string> subtreeName;     // 每个子树的名称（用于 split.json）
size_t currentPart = 0;                   // 当前正在写出的 part 编号
```

#### 3.3.2 新函数：computeSplitBins()

在 `exportGLTF()` 函数体开头（suffix 解析之后、do-while 循环之前）调用：

```cpp
// 递归统计子树权重
uint64_t countSubtreeWeight(const Node* node) {
  uint64_t w = 0;
  if (node->kind == Node::Kind::Group) {
    for (Geometry* geo = node->group.geometries.first; geo; geo = geo->next) {
      if (geo->triangulation) w += geo->triangulation->vertices_n;
      else w += 2;
    }
  }
  for (Node* child = node->children.first; child; child = child->next) {
    w += countSubtreeWeight(child);
  }
  return w;
}

// 枚举分割层子树并装箱
void computeSplitBins(Context& ctx, Store* store) {
  // 1. 递归找到 depth == splitLevel-1 的节点，枚举其 children
  //    （需处理 rotateZToY 根节点：若启用，实际层级偏移 +1）
  // 2. 对每个 child 计算 weight，记录 name
  // 3. 若子树数 < splitCount，缩减 splitCount 并告警
  // 4. LPT 贪心装箱 → 填充 ctx.subtreeBin
}
```

> **层级偏移注意**：当 `rotateZToY=true` 时，`buildGLTF` 会在最外层插入一个
> `"rvmparser-rotate-z-to-y"` 节点，`processChildren` 从 level=0 开始。
> 因此 store 中的 File 节点在 GLTF 中是 level=1，Model 是 level=2，site 是 level=3。
> 预扫描遍历时需考虑这个偏移：若 `rotateZToY`，则 store 中 depth `d` 对应 GLTF level `d+1`。
> 用户指定的 `splitLevel` 是 GLTF level，所以 store 中应找 depth = `splitLevel - 1`
> （rotateZToY 时）或 depth = `splitLevel`（不 rotateZToY 时）的节点的 children。

#### 3.3.3 processChildren 门控修改

将：
```cpp
if (ctx.split.index == ctx.split.choose) {
```
改为：
```cpp
bool include;
if (ctx.splitCount > 0) {
  include = (ctx.subtreeBin[ctx.split.index] == ctx.currentPart);
} else {
  include = (ctx.split.index == ctx.split.choose);
}
if (include) {
```

#### 3.3.4 processNode includeContent 修改

将：
```cpp
if (level < ctx.split.level && ctx.split.index != 0) {
  includeContent = false;
}
```
改为：
```cpp
if (level < ctx.split.level) {
  if (ctx.splitCount > 0) {
    // 均衡分割模式：分割层以上的几何/属性归 part 0
    if (ctx.currentPart != 0) includeContent = false;
  } else {
    // 原有模式：归第一个文件
    if (ctx.split.index != 0) includeContent = false;
  }
}
```

#### 3.3.5 exportGLTF 主循环修改

```cpp
bool exportGLTF(Store* store, Logger logger, const char* path,
                size_t splitLevel, size_t splitCount,
                bool rotateZToY, bool centerModel,
                bool includeAttributes, bool mergeGeometries,
                bool separateCylinders)
{
  // ... 现有 Context 初始化（包含 separateCylinders）...
  ctx.split.level = splitLevel;
  ctx.splitCount = splitCount;

  // ... 现有 suffix 解析 ...

  // ── 均衡分割：预扫描 + 装箱 ──
  if (ctx.splitCount > 1) {
    if (ctx.split.level == 0) {
      ctx.logger(2, "exportGLTF: --output-gltf-split-count requires --output-gltf-split-level > 0");
      return false;
    }
    computeSplitBins(ctx, store);
    // computeSplitBins 可能缩减 splitCount
  }

  // ── 写出循环 ──
  if (ctx.splitCount > 1) {
    // 均衡分割模式：按 part 编号循环
    for (size_t part = 0; part < ctx.splitCount; part++) {
      ctx.split.index = 0;
      ctx.currentPart = part;

      // 构造输出路径 {stem}{part}{suffix}
      std::vector<char> tmp(1);
      const char* currentPath = path;
      if (part != 0 || ctx.splitCount > 1) {
        // 均衡模式下所有文件都带编号（包括 part0）
        while (true) {
          int n = snprintf(tmp.data(), tmp.size(), "%s%zu%s", ctx.path, part, ctx.suffix);
          if (n < 0) { ctx.logger(2, "exportGLTF: sprintf error"); return false; }
          if (n < (int)tmp.size()) { currentPath = tmp.data(); break; }
          tmp.resize(n + 1);
        }
      }

      if (!processSubtree(ctx, currentPath, store->getFirstRoot())) return false;
      ctx.logger(0, "exportGLTF: Wrote %s (part %zu/%zu)", currentPath, part + 1, ctx.splitCount);
    }

    // 写 split.json
    if (!writeSplitManifest(ctx, path)) return false;
  } else {
    // 原有模式（split-count=0 或 1）：do-while 循环不变
    do {
      ctx.split.index = 0;
      // ... 现有代码 ...
    } while (ctx.split.choose < ctx.split.index);
  }

  return true;
}
```

#### 3.3.6 新函数：writeSplitManifest()

```cpp
bool writeSplitManifest(Context& ctx, const char* basePath) {
  // 构造路径：将 basePath 的 suffix 替换为 ".split.json"
  // 用 rapidjson 构建 JSON document
  // 写入文件
}
```

## 4. 不变量

- 所有 part 共享同一 origin（`calculateOrigin` 在 `buildGLTF` 中全局计算，不受 split 影响）。
- `rotate-z-to-y` 根节点每个 part 都有。
- 分割层以上的几何/属性只在 part 0，避免重复。
- `split-count=0` 时行为与现有完全一致（零回归）。

## 5. 边界情况

| 情况 | 处理 |
|------|------|
| 子树数 < split-count | 缩减 split-count，打印告警 |
| 单个子树 weight > 平均值 | 接受（该子树独占一个 part），打印告警 |
| split-count > 1 且 split-level = 0 | 报错退出 |
| 单文件超 4GB | 现有 uint32 检查已覆盖 |

## 6. 验收标准

对 HYP-2026-7-16.Rvm（735MB，93 万几何）：

```bash
rvmparser.exe --output-gltf=out.glb \
  --output-gltf-center=true --output-gltf-rotate-z-to-y=true \
  --output-gltf-attributes=true --output-gltf-merge-geos=true \
  --output-gltf-separate-cylinders=true \
  --output-gltf-split-level=3 --output-gltf-split-count=4 \
  --tolerance=0.1 --fixed-segments=12 \
  HYP-2026-7-16.Rvm
```

- [ ] 产出 4 个 GLB + 1 个 split.json
- [ ] 最大/最小文件 ≤ 2 倍
- [ ] 每个文件 JSON chunk < 300MB
- [ ] 总耗时 ≈ 单文件转换 + 10% 以内
- [ ] split.json 的 globalOrder 包含全部 149 个 site
- [ ] 回归：`--output-gltf-split-count=0` 行为不变
- [ ] 回归：仅 `--output-gltf-split-level`（旧模式）行为不变

## 7. 构建与部署

- 使用 `msvc15/rvmparser.sln` 构建（或用户现有构建流程）。
- 将产出的 `rvmparser.exe` 复制到 `e:\PDMS\test\rvmparser.exe` 替换。
