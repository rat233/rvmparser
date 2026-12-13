# 当前项目 RVM 文件解析与信息存储结构分析报告

- 分析日期：2026-08-24
- 分析范围：当前仓库中的 RVM 二进制解析器及其直接数据流
- 主要依据：[src/ParserRVM.cpp](src/ParserRVM.cpp)、[src/Store.h](src/Store.h)、[src/Store.cpp](src/Store.cpp)、[src/main.cpp](src/main.cpp)、[src/Tessellator.cpp](src/Tessellator.cpp)、[src/ExportGLTF.cpp](src/ExportGLTF.cpp)

> 本报告描述的是当前项目代码实际支持和实际存储的 RVM 子集，不等同于 AVEVA 官方 RVM 完整规范。凡是代码没有验证、解释或保存的字段，均明确标记为“未知”“忽略”或“派生”。

## 1. 结论摘要

当前项目的 RVM 解析有以下几个核心特征：

1. **RVM 是带块头的二进制顺序流。** 解析器不把文件映射为 C/C++ 固定结构体，而是按游标顺序读取块。每个块头包含 4 字节块名、一个指向下一块的绝对偏移和一个当前未解释的 `uint32` 字段。
2. **数值统一按大端读取。** `uint32` 和 IEEE-754 单精度浮点数都使用 big-endian 读取；字符串长度也是 big-endian。
3. **层级由 `CNTB`/`CNTE` 递归表达。** 解析后的主要树形关系是 `File -> Model -> Group -> Group...`，几何挂在 `Group` 上，兄弟节点和同组几何使用单向链表保存。
4. **解析器直接支持的主要块为** `HEAD`、`MODL`、`CNTB`、`CNTE`、`PRIM`、`OBST`、`INSU`、`COLR` 和 `END:`。其中 `OBST`、`INSU` 是带透明度的几何块，`COLR` 是模型级颜色记录。
5. **几何块共享一个公共前缀。** 公共部分包含块版本、几何 kind、12 个矩阵浮点数和 6 个局部包围盒浮点数；之后按 kind 读取具体参数。
6. **解析结果不保留原始 RVM 块。** 节点、字符串、几何和 FacetGroup 数据复制到 `Store` 的 arena；原始文件由 `main.cpp` 的内存映射提供，解析结束后映射可以释放。
7. **连接、三角化、颜色和组包围盒不是 RVM 原始字段。** 它们分别由 `connect`、`align`、`Colorizer`、`AddGroupBBox` 和 `Tessellator` 等后处理阶段计算或补充。
8. **三维模型表示由 11 种基础图元和非基础表示构成。** 基础图元是 kind 1 到 11 的参数化几何（见第 6 节）；非基础图元的表示形式包括 Line 线段、FacetGroup 任意多边形面组，以及“组层级 + 逐几何变换矩阵”把图元组合成复杂设备的实例化方式（见 6.11）。

## 2. 从文件到后处理的总体流程

### 2.1 调用入口

命令行程序在 [src/main.cpp](src/main.cpp) 中通过 `processFile` 打开并以内存映射方式读取文件，然后调用：

```cpp
parseRVM(store, logger, path, ptr, size)
```

因此解析器得到的是一段只读内存 `[ptr, ptr + size)`，不是文件流，也不负责打开或关闭文件。解析完成后，Windows 使用 `UnmapViewOfFile`，Linux/macOS 使用 `munmap`。

在正常主流程中，RVM 解析完成后大致经过以下阶段：

```text
RVM bytes
  -> parseRVM
  -> Store: File / Model / Group / Geometry / Color
  -> parseAtt（可选的外部 .att/.txt 属性文件）
  -> flatten / discard（可选的层级整理）
  -> connect + align（根据几何形状和变换推导连接）
  -> AddGroupBBox（根据几何重新计算组包围盒）
  -> Tessellator（生成三角网格）
  -> OBJ / GLTF / JSON / REV 导出
```

`.att` 或 `.txt` 不是 RVM 的内嵌块；它们由 [src/ParserAtt.cpp](src/ParserAtt.cpp) 单独解析，并把属性放到 `Node::attributes`。

### 2.2 当前解析器期待的顶层顺序

`parseRVM` 强制要求前两个块依次为：

```text
HEAD
MODL
```

随后进入根级循环，直到遇到 `END:`：

```text
HEAD
MODL
  COLR                 （零个或多个，模型级）
  CNTB                 （零个或多个，组树入口）
    ...
  CNTE                 （通常由 CNTB 消费；根级额外 CNTE 会被忽略）
END:
```

代码的根级 `switch` 中虽然有 `PRIM` 分支，但 `parse_prim` 要求当前栈顶是 `Group`，而 `MODL` 后栈顶是 `Model`，所以根级直接出现 `PRIM` 实际上会失败。`OBST` 和 `INSU` 只在 `CNTB` 的子块循环中被接受。

当前实现只创建一个 `File` 和一个 `Model`；在同一份 RVM 中再次遇到 `MODL` 会被当作未知块。程序可以通过多次调用 `parseRVM` 把多个 RVM 文件挂到同一个 `Store` 的根列表中。

## 3. RVM 二进制基础编码

### 3.1 基础读取类型

| 类型 | 文件编码 | 当前实现 | 备注 |
|---|---|---|---|
| `uint8` | 1 字节 | `read_uint8` | 不做转换 |
| `uint32` | 4 字节 big-endian | `read_uint32_be` | 块版本、kind、长度、计数和偏移均使用此形式 |
| `float32` | 4 字节 big-endian | `read_float32_be` | 先拼成 `uint32`，再通过 union 解释为 `float` |
| 块 ID | 4 组 `00 00 00 char` | `parse_chunk_header` | 不是普通的连续 ASCII 四字节；每个字符占一个 4 字节槽位 |

浮点解码依赖主机使用兼容的 IEEE-754 `float` 表示。解析器没有针对 NaN、无穷大或非法浮点数做通用校验。

### 3.2 块头结构

从当前游标开始，一个完整块头的代码级布局为 24 字节：

| 相对偏移 | 长度 | 含义 | 当前处理 |
|---:|---:|---|---|
| `0..15` | 16 | 4 个字符槽位，每个为 `00 00 00 <ASCII>` | 取每个槽位的第 4 字节组成 `id[4]`；前三字节在 Debug 构建用 `assert` 检查为 0 |
| `16..19` | 4 | `next_chunk_offset`，big-endian `uint32` | 解释为从文件起点算起的绝对字节偏移，指向当前块解析完成后应到达的位置 |
| `20..23` | 4 | `dunno`，big-endian `uint32` | 读出但完全忽略，语义未知 |

块体紧随 24 字节块头之后。`next_chunk_offset` 不是当前块长度；代码通过

```text
current_offset = curr_ptr - base_ptr
```

将块体解析后的游标与该绝对偏移比较。因此它通常应指向下一个块头的起始位置。

### 3.3 字符串结构

`read_string` 的行为是：

```text
uint32 length                 big-endian
byte payload[4 * length]      固定占满 4 * length 字节
```

代码将 `length` 解释为 **4 字节槽位的数量**，而不是字节数。它在完整的 `4 * length` 字节中查找第一个 `NUL`，只把 NUL 之前的字节交给 `Store::strings.intern`，但游标仍然跳过完整的 `4 * length` 字节。

因此需要区分：

- 存储到 `Store` 的是第一个 NUL 前的字符串内容；
- 文件中实际占用的空间仍是 `4 + 4 * length` 字节；
- 当前代码没有根据 `HEAD.encoding` 对 RVM 字符串做编码转换；
- 字符串会进入 `StringInterning`，相同内容在 `Store` 内共享一份存储。

## 4. 文件整体和块层级

### 4.1 树形关系

解析器维护 `Context::group_stack`：

```text
stack[0] = File node
stack[1] = Model node
stack[2..] = 当前 CNTB 路径上的 Group nodes
```

进入 `CNTB` 时创建并压入一个 `Group`，离开其 `CNTE` 时弹出。`PRIM`、`OBST`、`INSU` 使用当前栈顶 Group 作为父节点。`COLR` 要求栈顶必须是 Model。

### 4.2 `HEAD`：文件级元数据

`HEAD` 块体由以下字段组成：

```text
uint32 version
string info
string note
string date
string user
if version >= 2:
    string encoding
```

解析后创建 `Node::Kind::File`，映射关系如下：

| RVM 字段 | `Node::file` 字段 | 说明 |
|---|---|---|
| `info` | `info` | 文件信息字符串 |
| `note` | `note` | 文件备注 |
| `date` | `date` | 文件日期 |
| `user` | `user` | 用户信息 |
| `encoding` | `encoding` | 仅在版本 >= 2 时读取；旧版本填空字符串 |
| 无对应块字段 | `path` | 使用 `parseRVM` 的外部文件路径，不是从 HEAD 读取 |
| `version` | 无 | 只用于判断是否读取 `encoding`，不存入 Node |

`HEAD` 解析后会校验 `next_chunk_offset`。文件节点本身不保存原始块版本或偏移。

### 4.3 `MODL`：模型级元数据

`MODL` 块体为：

```text
uint32 version
string project
string name
```

解析器把 Model 节点挂到 File 节点下：

| RVM 字段 | `Node::model` 字段 | 说明 |
|---|---|---|
| `project` | `project` | 项目名 |
| `name` | `name` | 模型名 |
| `version` | 无 | 读取但未解释、未保存 |
| 后续 `COLR` | `colors` 链表 | 不是 Model 的普通标量字段，而是独立颜色记录链表 |

`MODL` 结束位置会经过偏移校验。

### 4.4 `COLR`：模型级颜色记录

`COLR` 只允许在 Model 上下文中出现，块体为：

```text
uint32 colorKind
uint32 colorIndex
uint8  rgb[3]
uint8  padding
```

解析结果是一个 `Color`，插入 `model.colors` 的单向链表：

| RVM 字段 | `Color` 字段 |
|---|---|
| `colorKind` | `colorKind` |
| `colorIndex` | `colorIndex` |
| `rgb[0..2]` | `rgb[0..2]` |
| 最后 1 字节 | 不保存；代码直接跳过 |

当前解析阶段不会把 `COLR.rgb` 直接写入 `Geometry::color`。几何的最终颜色还可能由 `Colorizer` 根据组 material 或外部属性计算，因此不能把 `COLR` 和最终 GLTF material 一一等同。

### 4.5 `CNTB`：组开始块

`CNTB` 的固定部分为：

```text
uint32 version
string name
float32 translation[3]
uint32 material
if version > 2:
    uint8  transparency
    uint8  extra1
    uint8  extra2
    uint8  extra3
```

解析后的字段：

| RVM 字段 | `Node::group` 字段 | 当前行为 |
|---|---|---|
| `name` | `name` | 通过字符串池保存 |
| `translation[3]` | `translation[3]` | 每个分量都乘以 `0.001f` 后保存；代码按米制内部值使用 |
| `material` | `material` | 原样保存为 `uint32_t` |
| 版本大于 2 时第 1 个额外字节 | `transparency` | 解释为 0 到 100 的透明度百分比，并继承给该组的 PRIM |
| 版本大于 2 时其余字节 | 无 | 第二字节可能表示 obstruction/insulation 的假设只写在注释中，当前不解释；第三、第四字节要求为 0 |
| `version` | 无 | 只决定是否读取额外 4 字节 |

透明度继承规则：

- 新建 Group 时，如果父节点也是 Group，则从父 Group 继承透明度；
- 根 Group 的初始透明度来自新节点的零初始化，通常为 0；
- 版本大于 2 的当前 `CNTB` 额外字段会覆盖继承值；
- `PRIM` 不带自己的透明度字段，因此使用父 Group 的透明度；
- `OBST` 和 `INSU` 在各自几何块中带有显式透明度。

`translation` 是 Group 上的参考点/元数据。代码注释特别说明它看起来可作为组内局部坐标参考，但几何的实际变换并不相对于该字段；几何自身的世界变换由 `Geometry::M_3x4` 承担。

`CNTB` 的固定部分结束时会校验偏移，期望下一个位置是第一个子块头。之后递归处理以下子块：

```text
CNTB   嵌套组
PRIM   普通几何
OBST   obstruction 几何
INSU   insulation 几何
```

子块顺序在代码中没有强制要求，组可以先有子组再有几何，也可以交错出现。遇到 `CNTE` 后读取一个版本 `uint32` 并弹出当前 Group。

### 4.6 `CNTE`：组结束块

当前代码只读取：

```text
uint32 version
```

这个版本值不保存，也没有单独的结束节点。通常 `CNTE` 由所在 `CNTB` 的递归函数消费；根级额外 `CNTE` 会被记录一条 warning 后忽略。

需要注意：`CNTE` 自己的 `next_chunk_offset` 当前没有调用 `verifyOffset` 校验。因此它的块体边界约束弱于 `HEAD`、`MODL`、`PRIM` 和 `COLR`。

### 4.7 `END:`：文件结束标记

根级循环在读到块 ID `END:` 时停止。当前实现只解析了 `END:` 的块头，没有读取或解释其块体，也没有检查游标是否正好位于文件末尾。

因此：

- `END:` 的块头可以作为当前实现的终止标记；
- `END:` 后是否存在额外字段，代码没有给出可靠结论；
- 文件没有 `END:` 但游标到达 `end_ptr` 时，当前循环也可能正常结束并返回成功；
- 遇到 `END:` 后的尾部字节不会被当前解析器检查。

## 5. 几何块的公共结构

### 5.1 块类型与公共前缀

`PRIM`、`OBST` 和 `INSU` 都进入 `parse_prim`。公共前缀为：

```text
uint32 version
uint32 kind
float32 M_3x4[12]
float32 bboxLocal[6]
if block is OBST or INSU:
    uint8 transparency
    uint8 padding[3]
kind-specific payload
```

公共字段在 `Geometry` 中的对应关系：

| RVM 字段 | `Geometry` 字段 | 说明 |
|---|---|---|
| `version` | 无 | 读取但未解释、未保存 |
| `kind` | `kind` | 1 到 11 映射到 `Geometry::Kind` |
| `M_3x4[12]` | `M_3x4` | 原样按大端 float 读取；内部按列存储的 3x4 仿射矩阵 |
| `bboxLocal[6]` | `bboxLocal` | 前 3 个是 min，后 3 个是 max |
| 变换后的包围盒 | `bboxWorld` | 解析时由 `transform(M_3x4, bboxLocal)` 计算 |
| 块 ID `PRIM` | `type = Primitive` | 不额外消耗透明度字段 |
| 块 ID `OBST` | `type = Obstruction` | 读取块内透明度 |
| 块 ID `INSU` | `type = Insulation` | 读取块内透明度 |

矩阵的 12 个 float 在 C++ 内存中的顺序是：

```text
M_3x4.data[0..2]   = 第一列 (m00, m10, m20)
M_3x4.data[3..5]   = 第二列 (m01, m11, m21)
M_3x4.data[6..8]   = 第三列 (m02, m12, m22)
M_3x4.data[9..11]  = 平移列 (m03, m13, m23)
```

按通常的行列式写法，它表示：

```text
[ m00  m01  m02  m03 ]
[ m10  m11  m12  m13 ]
[ m20  m21  m22  m23 ]
```

解析阶段不会把 `M_3x4` 或几何尺寸统一乘以 `0.001`；代码明确做 `0.001` 缩放的是 `CNTB.translation`。几何参数和矩阵的实际单位应结合具体 RVM 生成器验证。

`bboxWorld` 是把局部包围盒的 8 个角点经过 `M_3x4` 变换后重新求 min/max 得到的轴对齐包围盒。它不是文件中单独存储的第二个包围盒。

### 5.2 几何对象中哪些字段是输入，哪些是派生

`Geometry` 中下列字段直接或间接来自 RVM：

- 直接来自块：`kind`、`type`、`transparency`、`M_3x4`、`bboxLocal`、对应联合体 payload；
- 解析时派生：`bboxWorld`；
- Store 管理：`id`、`next`；`id` 初始为几何分配序号，后续某些 pass 可能改成组 ID；
- 后处理结果：`triangulation`、`connections`、`sampleStartAngle`、`colorName`、通常的 `color`；
- 临时或扩展用途：`clientData`、`next_comp`。

## 6. 11 种几何 kind 的 payload

下面的顺序是 `parse_prim` 实际读取顺序。每个 float 占 4 字节 big-endian；表中的“额外大小”不包含公共前缀。

| kind | `Geometry::Kind` | 额外 payload 顺序 | 大小 | 存储位置 |
|---:|---|---|---:|---|
| 1 | `Pyramid` | `bottom[0..1]`, `top[0..1]`, `offset[0..1]`, `height` | 7 个 float = 28 B | `geo->pyramid` |
| 2 | `Box` | `lengths[0..2]` | 3 个 float = 12 B | `geo->box` |
| 3 | `RectangularTorus` | `inner_radius`, `outer_radius`, `height`, `angle` | 4 个 float = 16 B | `geo->rectangularTorus` |
| 4 | `CircularTorus` | `offset`, `radius`, `angle` | 3 个 float = 12 B | `geo->circularTorus` |
| 5 | `EllipticalDish` | `baseRadius`, `height` | 2 个 float = 8 B | `geo->ellipticalDish` |
| 6 | `SphericalDish` | `baseRadius`, `height` | 2 个 float = 8 B | `geo->sphericalDish` |
| 7 | `Snout` | `radius_b`, `radius_t`, `height`, `offset[0..1]`, `bshear[0..1]`, `tshear[0..1]` | 9 个 float = 36 B | `geo->snout` |
| 8 | `Cylinder` | `radius`, `height` | 2 个 float = 8 B | `geo->cylinder` |
| 9 | `Sphere` | `diameter` | 1 个 float = 4 B | `geo->sphere` |
| 10 | `Line` | `a`, `b` | 2 个 float = 8 B | `geo->line` |
| 11 | `FacetGroup` | 见下节的可变长结构 | 可变 | `geo->facetGroup` |

这 11 种 kind 构成当前项目已知的全部基础图元种类。各 kind 的形状语义依据参数命名与下游代码（[src/TriangulationFactory.cpp](src/TriangulationFactory.cpp)、[src/Connect.cpp](src/Connect.cpp)、[src/Align.cpp](src/Align.cpp)）中的实际使用方式归纳：

| kind | 名称 | 形状语义 |
|---:|---|---|
| 1 | Pyramid | 矩形截面渐变体（四棱台）：局部 z 轴上下对称于原点，底面尺寸 `bottom` 位于 `z = -height/2`，顶面尺寸 `top` 位于 `z = +height/2`，两个截面沿 `offset` 方向相互错开；两端面为矩形 |
| 2 | Box | 以局部原点为中心、三轴边长为 `lengths[0..2]` 的长方体，六个矩形面 |
| 3 | RectangularTorus | 绕局部 z 轴的圆弧环段：截面为 `inner_radius..outer_radius` 与 `±height/2` 之间的矩形环带，弧角 `angle`，两端面为矩形 |
| 4 | CircularTorus | 圆截面弯头：管截面半径 `radius`，绕距局部原点 `offset` 的圆心弯曲 `angle` 弧度 |
| 5 | EllipticalDish | 底圆半径 `baseRadius`、高 `height` 的碟形封头，三角化走 `sphereBasedShape` |
| 6 | SphericalDish | 底圆半径 `baseRadius`、矢高 `height` 的球面碟形封头；下游按 `(baseRadius² + height²) / (2·height)` 反推球半径 |
| 7 | Snout | 圆锥台：底半径 `radius_b`、顶半径 `radius_t`、高 `height`，端面可偏移 `offset`，底/顶端面可分别按 `bshear`/`tshear` 剪切形成斜切端面 |
| 8 | Cylinder | 半径 `radius`、高 `height` 的圆柱 |
| 9 | Sphere | 直径 `diameter` 的球，三角化使用 `diameter / 2` 作为半径 |
| 10 | Line | 局部 x 轴上的线段 `(a, 0, 0)..(b, 0, 0)`，不生成面片 |
| 11 | FacetGroup | 任意多边形面组，见 6.10，是唯一非参数化的可变长 payload |

在连接推导中，Pyramid、Box、RectangularTorus 的端口为矩形接口（Square），CircularTorus、EllipticalDish、SphericalDish、Snout、Cylinder 的端口为圆接口（Circular），Sphere、Line、FacetGroup 不产生端口（接口 Undefined）。

角度字段在解析时没有转换；下游连接和三角化代码直接把它们交给 `sin`、`cos` 等函数，因此当前项目按弧度语义使用角度。

### 6.1 Pyramid

```text
float bottom[2]
float top[2]
float offset[2]
float height
```

所有值均以 `Geometry::pyramid` 的命名字段保存。连接推导阶段把它看作具有矩形侧面和上下端面的截面变化体。

### 6.2 Box

```text
float lengths[3]
```

保存到 `Geometry::box.lengths`。连接推导和三角化分别使用它生成六个矩形面。

### 6.3 RectangularTorus

```text
float inner_radius
float outer_radius
float height
float angle
```

保存到 `Geometry::rectangularTorus`。`angle` 不在解析时换算。

### 6.4 CircularTorus

```text
float offset
float radius
float angle
```

保存到 `Geometry::circularTorus`。

### 6.5 EllipticalDish 和 SphericalDish

两者的文件 payload 都是：

```text
float baseRadius
float height
```

但下游的几何生成公式不同：椭圆碟使用固定半圆参数，球面碟根据半径和高度反推球半径及圆弧。

### 6.6 Snout

文件读取顺序为：

```text
float radius_b
float radius_t
float height
float offset[2]
float bshear[2]
float tshear[2]
```

`Store.h` 中联合体内字段声明顺序不同，但解析器按字段名写入，因此逻辑映射不依赖声明顺序。`bshear` 和 `tshear` 会在连接推导和三角化阶段参与端部方向计算。

### 6.7 Cylinder

```text
float radius
float height
```

保存到 `Geometry::cylinder`，三角化阶段根据半径、矩阵缩放和容差生成圆周采样。

### 6.8 Sphere

```text
float diameter
```

保存到 `Geometry::sphere.diameter`。三角化时使用 `diameter / 2` 作为球半径。

### 6.9 Line

```text
float a
float b
```

保存到 `Geometry::line`。下游 GLTF 导出把它解释为局部 x 轴上的两个点 `(a, 0, 0)` 和 `(b, 0, 0)`，再应用 `M_3x4`。Line 不进入普通三角化流程。

### 6.10 FacetGroup

FacetGroup 是当前唯一的可变长原始几何 payload：

```text
uint32 polygons_n
repeat polygons_n times:
    uint32 contours_n
    repeat contours_n times:
        uint32 vertices_n
        repeat vertices_n times:
            float vertex[3]
            float normal[3]
```

对应的内存结构为：

```text
Geometry::facetGroup
  .polygons_n
  .polygons -> Polygon[polygons_n]
      Polygon
        .contours_n
        .contours -> Contour[contours_n]
            Contour
              .vertices_n
              .vertices -> float[3 * vertices_n]
              .normals  -> float[3 * vertices_n]
```

具体存储特点：

- `Polygon` 和 `Contour` 数组通过 `Store::arena` 分配；
- 顶点和法线是两块分离的连续 `float` 数组；
- 第 `i` 个顶点的坐标位于 `vertices[3*i .. 3*i+2]`，法线位于 `normals[3*i .. 3*i+2]`；
- 文件中没有三角形索引；轮廓会在 `Tessellator::facetGroup` 中进一步三角化；
- 顶点和法线在解析时保持几何局部坐标，变换由后续阶段使用 `M_3x4` 完成。

### 6.11 非基础图元的其他三维模型表示形式

当前项目支持的几何中，除 6.1 到 6.9 的参数化基础图元外，还存在以下非基础图元的三维模型表示形式：

1. **Line 线段表示（kind 10）。** Line 只有 `a`、`b` 两个参数，描述局部 x 轴上的一条线段，不进入三角化流程，GLTF 导出中单独处理。它表达的是中心线/线框类几何，而不是面片。
2. **FacetGroup 任意多边形面组（kind 11）。** FacetGroup 不依赖参数化公式，直接存储多边形轮廓、顶点坐标和逐顶点法线，可以表达任意形状（含带内洞的轮廓和自由多面体），再由 `Tessellator::facetGroup` 三角化。它是当前 RVM 子集中唯一的自由网格表示，也是复杂异形部件在 RVM 中的承载方式。
3. **组层级与实例变换的组合表示。** 复杂设备不对应单一图元，而是由 `CNTB` 组树组织大量基础图元，每个几何通过自身 `M_3x4` 放置到目标位姿。RVM 的完整模型表示是“参数化图元 + 层级变换”的组合；当前项目代码中没有遇到或保存布尔运算、NURBS 曲面等其他表示形式。
4. **`Geometry::Type` 语义标记。** `PRIM`/`OBST`/`INSU` 三种块产生 Primitive/Obstruction/Insulation 三种 Type。它们复用同一套 11 种 kind，仅在语义（普通几何、遮挡体、保温层）和透明度来源上不同，不引入新的几何表示。

需要说明：Line 与 FacetGroup 虽然在 kind 编号 1..11 之内，但从表示形式上看它们不是参数化基础图元——Line 退化为线段，FacetGroup 展开为任意网格。

## 7. `Store` 中的实际存储结构

### 7.1 顶层对象关系

`Store` 的主要关系可以概括为：

```text
Store
  roots: ListHeader<Node>
    File Node
      children: ListHeader<Node>
        Model Node
          colors: ListHeader<Color>
          children: ListHeader<Node>
            Group Node
              attributes: ListHeader<Attribute>
              children: ListHeader<Node>  -> 嵌套 Group
              geometries: ListHeader<Geometry>
                Geometry -> Geometry -> ...
```

所有链表都由 `first`、`last` 两个指针维护，节点通过 `next` 连接，基本保持 RVM 文件中的出现顺序。

### 7.2 `Node`

`Node` 的公共部分：

| 字段 | 类型 | 用途 |
|---|---|---|
| `next` | `Node*` | 同级兄弟节点链表 |
| `children` | `ListHeader<Node>` | File 的 Model 子节点，或 Group 的子 Group |
| `attributes` | `ListHeader<Attribute>` | 外部 ATT 属性；RVM 解析本身不填充 |
| `kind` | `File/Model/Group` | 决定 union 当前有效成员 |
| `flags` | 枚举 | 后处理阶段使用的标志位 |

`Node` 使用 union 保存三种不同的内容：

#### File union

```cpp
info, note, date, user, encoding, path
```

来源主要是 `HEAD` 和 `parseRVM` 的外部路径。

#### Model union

```cpp
colors: ListHeader<Color>
project
name
```

来源主要是 `MODL` 和 `COLR`。

#### Group union

```cpp
geometries: ListHeader<Geometry>
name
bboxWorld
material
transparency
id
translation[3]
clientTag
```

其中：

- `name`、`translation`、`material`、初始 `transparency` 来自 `CNTB`；
- `bboxWorld` 不是直接保存的 RVM 组包围盒，通常由 `AddGroupBBox` 根据子几何重新计算；
- `id`、`clientTag` 是项目内部字段，不是当前 RVM 块中的字段；
- `geometries` 保存当前组直接拥有的几何，不包含后代组的几何。

### 7.3 `Geometry`

`Geometry` 是组内的单向链表元素。公共字段包括：

```cpp
Geometry* next
Triangulation* triangulation
Geometry* next_comp
Connection* connections[6]
const char* colorName
void* clientData
uint32_t color
Kind kind
Type type
uint32_t transparency
unsigned id
Mat3x4f M_3x4
BBox3f bboxLocal
BBox3f bboxWorld
float sampleStartAngle
union { ... kind-specific fields ... }
```

其中 union 的有效成员由 `kind` 决定，详见第 6 节。解析器只负责初始化与 RVM 对应的那部分；`triangulation`、`connections`、颜色和部分辅助字段由后续 pass 使用。

`Store::newGeometry` 为几何分配一个初始 `id`，把它插入父 Group 的 `geometries` 链表，并把分配计数加一。几何对象及其可变长 FacetGroup 数据均由 arena 管理，不需要逐个释放。

### 7.4 字符串、对象和数组的生命周期

`Store` 有两个重要 arena：

- `arena`：Node、Geometry、Color、Attribute、FacetGroup 数组及字符串相关数据；
- `arenaTriangulation`：三角化产生的顶点、法线、纹理坐标和索引等。

`StringInterning` 自己包含 arena 和 map。RVM 字符串通过 `intern` 复制并去重，所以 `Node` 中的字符串指针不依赖原始 RVM 映射的生命周期。

### 7.5 非 RVM 原始字段

以下结构虽然出现在 `Store.h`，但不是 `parseRVM` 从 RVM 块直接读取的：

| 结构/字段 | 产生阶段 | 作用 |
|---|---|---|
| `Attribute` | `parseAtt` | 外部属性文件键值对 |
| `Triangulation` | `Tessellator` | 三角形顶点、法线、索引、误差 |
| `Connection` | `connect` | 基于相邻几何端口推导的连接关系 |
| `Geometry::color/colorName` | `Colorizer` 或其他后处理 | 最终显示颜色/材质信息 |
| `group.bboxWorld` | `AddGroupBBox` | 汇总本组及后代几何的世界包围盒 |
| `sampleStartAngle` | `align` | 相邻圆周几何的采样对齐结果 |
| `next_comp` | 几何合并等内部流程 | 复合几何链表辅助字段 |

## 8. 后处理如何使用解析结果

### 8.1 连接与对齐

[src/Connect.cpp](src/Connect.cpp) 根据 `Geometry::Kind` 和几何参数推导端口位置、法线和连接类型，再把端口通过 `M_3x4` 转到公共坐标中。匹配成功后创建 `Connection`，并写回两端 Geometry 的 `connections[6]`。

这说明 RVM 中没有直接保存 `Connection` 结构；连接是从几何形状、尺寸和变换推算出来的。

[src/Align.cpp](src/Align.cpp) 以及相关流程会使用连接信息调整相邻圆周几何的采样起始角。`sampleStartAngle` 不是 RVM 原始字段。

### 8.2 组包围盒

[src/AddGroupBBox.cpp](src/AddGroupBBox.cpp) 遍历组内 Geometry 的 `bboxWorld`，再从子组向父组汇总。因此：

- 几何的 `bboxWorld` 在 `parse_prim` 中先由局部包围盒和几何矩阵计算；
- Group 的 `bboxWorld` 通常在解析后才计算；
- 对组包围盒的读取或保存不能从当前 `parseRVM` 代码中推断出来。

### 8.3 三角化

[src/Tessellator.cpp](src/Tessellator.cpp) 根据 `Geometry::Kind` 选择对应工厂函数：

```text
Pyramid          -> pyramid
Box              -> box
RectangularTorus -> rectangularTorus
CircularTorus    -> circularTorus
EllipticalDish   -> sphereBasedShape
SphericalDish    -> sphereBasedShape
Snout            -> snout
Cylinder         -> cylinder
Sphere           -> sphereBasedShape
FacetGroup       -> facetGroup
Line             -> 不做普通三角化
```

生成的 `Triangulation` 写入 `store->arenaTriangulation`，并挂到 Geometry 的 `triangulation` 指针上。三角化使用几何参数和矩阵缩放；原始 RVM 中的参数仍保留在 Geometry 中。

### 8.4 GLTF 导出

[src/ExportGLTF.cpp](src/ExportGLTF.cpp) 主要使用：

- Geometry 的 `triangulation` 产生 POSITION、NORMAL 和 index buffer；
- Geometry 的 `M_3x4` 产生 GLTF node matrix，或在合并几何时把顶点/法线转换到公共坐标；
- Geometry 的 `color` 和 `transparency` 生成材质；
- Node 的 `name` 和外部属性生成节点信息及可选的 `extras`；
- Node/Geometry 层级决定 GLTF 节点树和分割层级。

导出阶段可从世界坐标中减去模型 origin，也可加入 Z 到 Y 的旋转。这些都是输出变换，不是 RVM 解析时修改文件坐标。

## 9. 偏移校验、支持范围和健壮性边界

### 9.1 当前做的校验

`verifyOffset` 会把当前游标相对于文件起点的偏移与块头中的 `next_chunk_offset` 比较。当前明确调用它的块包括：

- `HEAD`
- `MODL`
- `CNTB` 的固定头部（校验到第一个子块头）
- `PRIM` / `OBST` / `INSU`
- `COLR`

未知块 ID 会设置 `Store::errorString` 并返回失败。未知几何 kind 也会设置错误并返回失败。

### 9.2 当前没有完整验证的部分

以下是实现级的边界，应在扩展解析器或处理不可信文件时特别注意：

1. **读取辅助函数本身不检查 `end_ptr`。** `read_uint8`、`read_uint32_be` 和 `read_float32_be` 假设调用方已经保证剩余字节足够；`read_string` 也没有先确认 `4 * length` 字节存在。截断或恶意长度可能导致越界读取。
2. **块头字段 `dunno` 被忽略。** 其非零、版本含义或与偏移的关系没有验证。
3. **版本号大多只被读取。** `MODL`、几何块和 `CNTE` 的版本没有分支处理；`HEAD` 版本只控制 `encoding`，`CNTB` 版本只控制额外 4 字节。
4. **`CNTE` 的偏移没有验证。** 读取完一个 `uint32` 后直接返回。
5. **`END:` 不完整消费。** 只识别块 ID，不读取其余内容，也不验证文件尾。
6. **根级几何分支不一致。** 根级 `PRIM` 虽然在 `switch` 中列出，但其父节点检查会拒绝；根级 `OBST` 和 `INSU` 根本不在允许分支中。
7. **透明度 padding 检查有实现细节。** `OBST/INSU` 的循环反复检查第二个字节，而不是分别检查三个 padding 字节；`CNTB` 的版本扩展只明确检查第三、第四字节为零，第二字节被保留为未知值。
8. **偏移是 32 位。** 块头只能表达 `0..0xffffffff` 范围的文件绝对偏移；虽然外层文件大小使用 `size_t`，解析校验仍把游标偏移转换为 `uint32_t`。
9. **不支持未知 primitive kind。** 一旦 kind 不在 1 到 11，整个 RVM 解析失败，而不是跳过未知几何。

### 9.3 需要通过样本或官方资料进一步确认的语义

当前代码能够确认“如何读取”和“保存到哪里”，但不能单独证明以下语义：

- 块头中第二个 `uint32` 的正式含义；
- 各块 `version` 的完整版本兼容规则；
- `CNTB` 版本大于 2 时额外 4 字节第二字节的正式含义；
- `COLR.colorKind` 和 `colorIndex` 的完整枚举语义；
- RVM 字符串 payload 的正式字符编码和 4 字节槽位的规范描述；
- 几何矩阵、尺寸参数和 Group translation 的原始单位规范。当前代码只明确把 Group translation 乘以 `0.001f`；
- `END:` 是否带有需要消费的正式块体。

## 10. 便于实现新解析器/诊断脚本的最小模型

如果要编写独立的 RVM 探测器，首先可以按下面的最小模型读取：

```text
readChunkHeader:
    read 4 times: 00 00 00 idByte
    read nextOffset: u32be
    read unknown: u32be

parseFile:
    require HEAD
    parse HEAD body
    require MODL
    parse MODL body
    while next chunk is not END::
        if CNTB: recursively parse group contents
        if COLR: parse model color
        if unexpected CNTE at root: consume its version and continue
        otherwise: reject
```

组和几何的递归模型为：

```text
parse CNTB:
    read version, name, translation[3], material
    if version > 2: read transparency extension
    verify cursor == nextOffset
    while next child is not CNTE:
        CNTB -> recurse
        PRIM/OBST/INSU -> parse common geometry prefix + kind payload
    consume CNTE.version
```

独立工具应保留以下诊断信息，便于和当前解析器对照：

- 当前块起始偏移和块 ID；
- 块头中的 `next_chunk_offset` 与实际游标；
- 块版本、kind 和字符串的原始槽位长度；
- Group 的原始 translation 与乘以 `0.001` 后的值；
- 每个 FacetGroup 的 polygon、contour、vertex 计数；
- `END:` 之后是否还有尾部数据。

## 11. 代码索引

- RVM 块读取、块分派和递归： [src/ParserRVM.cpp](src/ParserRVM.cpp)
- 内存对象、几何联合体、FacetGroup、Color、Connection： [src/Store.h](src/Store.h)
- arena 分配、链表插入、节点/几何创建和计数： [src/Store.cpp](src/Store.cpp)
- 矩阵、包围盒和向量的内存布局： [src/LinAlg.h](src/LinAlg.h)、[src/LinAlgOps.cpp](src/LinAlgOps.cpp)
- 文件映射和解析后的主流程： [src/main.cpp](src/main.cpp)
- 外部属性解析接口： [src/Parser.h](src/Parser.h)、[src/ParserAtt.cpp](src/ParserAtt.cpp)
- 连接推导： [src/Connect.cpp](src/Connect.cpp)
- 组包围盒： [src/AddGroupBBox.cpp](src/AddGroupBBox.cpp)
- 三角化： [src/Tessellator.h](src/Tessellator.h)、[src/Tessellator.cpp](src/Tessellator.cpp)
- GLTF 使用和输出变换： [src/ExportGLTF.cpp](src/ExportGLTF.cpp)
- 项目功能概览和命令行说明： [README.md](README.md)

---

## 12. PDMS RVM 源数据边界 vs `rvmparser` 已知遗漏项（实测核查）

以下清单基于 **PDMS 12.1.SP4（`SAM / SAMPLE` MDB）全量导出对照** 实测整理，用于快速区分“RVM 文件本身就没有导出”还是“`rvmparser` 解析/转换链路尚待完善”。

### 12.1 RVM 文件本身固有的缺失（换用任何 RVM 解析器也无法获得）

1. **受导出 MDB 与表示设置（`REPRE`）约束**：未在 PDMS 导出阶段开启 `repre obst on` / `repre insu on` 时，文件中完全没有 `OBST` / `INSU` 块；若仅从局部 MDB（如 `/PIPE`）导出，则只包含该 MDB 挂载的元素。
2. **参数化截面与元件库关联丢失**：
   - 钢结构 `SCTN`/`GENSEC`/`PANE`/`AEXTR` 在 PDMS 导出 RVM 时已预先乘以世界变换并离散为世界坐标 `FacetGroup`（对应 `M_3x4 = 0.001 * I`），RVM 内不再保留 `SPRF`/`SPRO` 截面规格、`POSS`/`POSE`、`JUSL`/`BANG`。
   - 元件库引用（`SPRE`/`CATR`）、连接端口（`PPOS`/`PDIR`/`PBOR`/`PCON`）、管道隐式直管段 `TUBI` 的 `ITLE`/`LBOR`/`SPRE`（RVM 中直管段直接作为 `Cylinder` 归属在 `BRAN` 下，不保留前序元件 `RefNo`）。
   - `Draft`（`PADD`）、`Catalog`、`Property`、`Dictionary`、`SystemDB`（人员/团队/MDB/权限）不在 `.rvm` 中；常规工程属性依赖配套 `.att` 文件且受导出时字段勾选范围限制。
3. **无显式负实体布尔节点**：即使开启 `export holes on`，RVM 仅体现为布尔后/多轮廓 `FacetGroup`，不保存 `NCYL`/`NBOX` 等负实体基元节点。

### 12.2 `rvmparser` 当前解析与导出链路尚待完善项

1. **原始图元参数与原生 `M_3x4` 未导出（已识别）**：
   - `Store` 内部完整保存了 11 类图元的 `M_3x4`、`bboxLocal`、`bboxWorld` 与原始尺寸参数（如圆柱半径/高、圆环半径/角度等），但当前标准 `--output-json` 仅输出节点树与 `bbox`，`--output-gltf` 仅输出三角网格与 `GL_LINES`，未保留原始图元参数；且 `align()` 会在三角化前修改相邻圆形图元的旋转基准。
2. **`Primitive` / `Obstruction` / `Insulation` 类型标记与同物同名拆组未区分**：
   - `ParserRVM.cpp` 在内存 `Geometry::type` 上区分了 `PRIM`（实体）、`OBST`（碰撞包络）与 `INSU`（保温层），但 `ExportGLTF.cpp` 导出 GLB 时**未在 mesh/primitive 或 `extras` 中写入 `geoType`**，且未向 JSON 导出该分类。
   - PDMS 导出带 `OBST`/`INSU` 的同一元件时往往在 RVM 中拆成多个**同名 `CNTB` 组**（如一个 `Obstruction` 组和一个 `Primitive` 组）；`ExportGLTF` 若启用合并或在前端按名称索引，容易发生混淆或覆盖。
3. **颜色与扩展字段的消费/校验遗漏**：
   - `COLR` 块只允许出现在 `MODL` 顶层（不支持组内局部调色板），且 `--output-json` 未输出 `COLR` 调色板与 `CNTB.translation`。
   - `CNTB`（`version > 2`）额外 4 字节中的第 2 字节（疑似组级 `OBST`/`INSU` 标志）被 `ParserRVM.cpp` 跳过丢弃，且对第 3/4 字节使用硬编码 `assert`；`OBST`/`INSU` 透明度的 3 个 padding 字节循环内仅反复检查 `curr_ptr[1]` 而非 `curr_ptr[i]`。
   - 遇到非预期 chunk（例如自定义扩展块）或 `kind > 11` 时 `ParserRVM.cpp` 直接失败中止，无容错跳过模式；`read_*` 底层未做边界长度检查，`END:` 块后内容未消费校验。
4. **`Line`（`kind == 10`）图元的管线差异**：
   - `ParserRVM.cpp` 与 `ExportGLTF.cpp` 支持将 `Line`（常见于未赋截面的 `SCTN`、`CABLE` 中心线）导出为 `GL_LINES`（`mode = 0x0001`），但 `Tessellator.cpp` 明确跳过三角化、`Triangulation == nullptr`，`ExportObj.cpp` 等消费三角化的模块会忽略 `Line`。
