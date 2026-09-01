# rvmparser

[![Build Status](https://github.com/cdyk/rvmparser/actions/workflows/build.yml/badge.svg)](https://github.com/rat233/rvmparser/actions/)
[![Publish](https://github.com/cdyk/rvmparser/actions/workflows/publish.yml/badge.svg)](https://github.com/rat233/rvmparser/actions/)

[English](README.md) | [中文](README_zh.md)

用于处理 AVEVA PDMS RVM 文件的工具。完全从零编写，追求**速度快、体积小、依赖极少**，可以方便地集成到现有项目中。

附带一个示例应用，功能包括：
- 读取 AVEVA PDMS 二进制 RVM 文件和属性（attribute）文件。
- 尝试匹配相邻几何体，以：
  - 避免在相邻形状之间添加内部封盖（cap）。
  - 对齐相邻形状的周向采样点。
- 按指定误差容差对基本几何体进行三角化。
- 可选地按照给定的组列表合并组。
- 将几何体导出为 Wavefront OBJ 文件
- 将几何体导出为 GLTF 文件
- 将属性导出为 JSON
- 将数据库导出为 .rev 文本文件

## 用法

```
Usage: rvmparser [options] files

扩展名为 .rvm 的文件被解释为几何体文件，扩展名为 .txt 或 .att 的文件被解释为属性文件。
一个 rvm 文件通常有对应的属性文件。

选项:
  --keep-regex=<keep-regex>           通过展平名称不匹配正则表达式的节点层级来裁剪层级结构。
                                      注意：必须是完整名称匹配正则，而不是名称的一部分，例如
                                      正则 ^/.* 匹配所有以 / 开头的名称。
  --keep-groups=filename.txt          提供要保留的组名列表。自身或子节点不在列表中的组，会被合并
                                      到第一个应保留的父组。
  --discard-groups=filename.txt       提供要丢弃的组名列表，每行一个名称。名称在列表中的组
                                      会连同其子节点一起被丢弃。默认不丢弃任何组。
  --output-json=<filename.json>       将带属性的层级结构写入 JSON 文件。
  --output-txt=<filename.txt>         将所有组名转储到文本文件。
  --output-rev=filename.rev           将数据库写入文本审阅文件。
  --output-obj=<filenamestem>         将几何体写入 obj 文件。会在文件名主干后添加 .obj 和 .mtl
                                      后缀。
  --output-gltf=<filename.gltf>       将几何体写入 GLTF 文件（纯 JSON，缓冲区以 base64 内联编码）
             或 <filename.glb>        或 GLB 文件（JSON 加二进制缓冲区的 GLB 容器格式）。文件
                                      类型由后缀决定。
  --output-gltf-attributes=<bool>     在节点的 extra 成员中包含 rvm 属性。默认值为 true。
  --output-gltf-center=<bool>         将模型定位到包围盒中心，并将该原点位置存入 asset 的 extra
                                      字段。当模型距离原点太远、float 精度成为问题时很有用。
                                      默认值为 false。
  --output-gltf-rotate-z-to-y=<bool>  在根节点下方添加一个额外节点，绕 X 轴顺时针旋转 90 度，
                                      使 +Z 轴映射到 +Y 轴（GLTF 文件的向上方向）。默认值为 true。
  --output-gltf-merge-geos=<bool>     若为 true，节点下的所有几何体会被合并，而不是用空的占位
                                      节点持有每一块几何体。这会将几何体变换到统一坐标系，
                                      如需避免可关闭此项。默认值为 true。
  --output-gltf-separate-cylinders=<bool>
                                      若为 true，直管段（直接挂在组上的圆柱）会被拆分为每段一个
                                      独立 mesh，而同组的其他几何体以及所有子组内容保持正常的
                                      合并行为。这样可以在不将管件拆成基本几何体的前提下分离
                                      直管段。默认值为 false。
  --output-gltf-split-level=<uint>    指定按层级切分输出文件的层级，0 表示不切分。切分点之下的
                                      几何体和属性包含在第一个文件中，后续文件只包含空节点用于
                                      表示层级结构。默认值为 0。
  --output-gltf-split-count=<uint>    与 --output-gltf-split-level 配合使用时，按几何体权重（顶点
                                      数）均衡装箱，将切分层级的子树分发到 N 个文件中，而不是
                                      每个子树一个文件。同时写出 {stem}.split.json 清单文件，
                                      记录各子树分到了哪个文件。默认值为 0（禁用，每个子树一个
                                      文件）。
  --group-bounding-boxes              在输出中包含组的包围盒线框。
  --color-attribute=key               指定包含颜色的属性键，空键表示使用组的材料 id。
  --tolerance=value                   三角化容差，以世界坐标系为单位。默认值为 0.1。
  --tessellation-strategy=<adaptive|fixed>
                                      圆形基本体（圆柱、环面、球体、短管、碟形封头）的三角化
                                      策略。
                                        adaptive: 段数随半径变化（基于矢高），半径越大段数越多。
                                                  原始行为。
                                        fixed:    所有圆形基本体使用相同的段数，与半径无关
                                                  （Navisworks 风格）。
                                      默认值为 fixed。
  --fixed-segments=<uint>             使用 'fixed' 三角化策略时，整圆使用的段数。默认值为 16。
  --cull-scale=value                  剔除小于 cull-scale 倍容差的物体。设为负值可禁用剔除。
                                      默认禁用。
```

### 直管分离模式

对于 PDMS 管道模型，逻辑层级结构为：

```
SITE > ZONE > PIPE > BRAN > elements
```

用于管段提取的推荐导出方式：

```
rvmparser.exe \
  --output-gltf-merge-geos=true \
  --output-gltf-separate-cylinders=true \
  --output-gltf=output.glb input.rvm
```

使用此组合时，BRAN 级容器中的直管段圆柱几何体会被输出为每段一个独立 mesh。管件保持成组，
其内部基本几何体（包括阀门、法兰、三通、弯头中使用的圆柱）仍合并为一个管件 mesh。导出器
依据层级关系和直接几何体类型做判断，不要求名称中包含 `of` 或 `of BRANCH` 之类的字样。

`--output-gltf-merge-geos=false` 仍可用，即原始的按基本体不合并模式。它与
`--output-gltf-separate-cylinders` 相互独立；当目标是只拆分直管、同时保持管件紧凑时，
请使用 `merge-geos=true` 配合 `separate-cylinders=true`。


## 从源码构建

克隆 git 仓库并更新子模块：
```
git submodule update --init --recursive
```
子模块依赖包括：
- [libtess2](https://github.com/memononen/libtess2) 用于对四边形更复杂的多边形进行三角化。
- [rapidjson](https://github.com/Tencent/rapidjson/) 用于将属性输出为 JSON。

项目只有少量源文件，因此应该可以很方便地配合任何构建系统使用。


### Windows (Visual Studio)

用 Visual Studio 打开 `msvc15\rvmparser.sln` 并构建解决方案。


### Linux 和 MacOS (gcc 或 clang)

进入 `make` 目录并执行 `make`。

### Linux 打包（x86_64 和 arm64）

仓库中包含用于 Linux `x86_64` (amd64) 和 `arm64` (aarch64) 的打包脚本。arm64 包由
x86_64 Linux 交叉编译。在仓库根目录安装好依赖后执行：

```
bash make/package-linux.sh
```

会生成：

```
dist/rvmparser-linux-x86_64.tar.gz
dist/rvmparser-linux-arm64.tar.gz
```

只构建单一架构时使用 `--arch x86_64` 或 `--arch arm64`。
脚本需要 `libs/rapidjson` 和 `libs/libtess2` 子模块：

```
git submodule update --init --recursive
```

在 Ubuntu/Debian 上，用以下命令安装编译器和打包工具：

```
sudo apt update
sudo apt install -y build-essential make tar g++-aarch64-linux-gnu
```

本机包需要 `gcc`/`g++`；arm64 包需要 `aarch64-linux-gnu-gcc`/`aarch64-linux-gnu-g++`。
脚本在开始构建前会检查并报告缺失的命令或子模块。


## 另请参阅
- [Plant Mock-Up Converter](https://github.com/benvautrin/pmuc)。

## 许可证

本应用基于 MIT 许可证（见 LICENSE）免费向所有人开放。
