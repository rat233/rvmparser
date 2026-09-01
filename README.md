# rvmparser

[![Build Status](https://github.com/cdyk/rvmparser/actions/workflows/build.yml/badge.svg)](https://github.com/rat233/rvmparser/actions/)
[![Publish](https://github.com/cdyk/rvmparser/actions/workflows/publish.yml/badge.svg)](https://github.com/rat233/rvmparser/actions/)

[English](README.md) | [中文](README_zh.md)

Code to work with AVEVA PDMS RVM files. Written completely from scratch, intended to be very fast, small, and with _little dependencies_, so it is trivial to include in existing projects.

Includes a sample application that:
- Reads AVEVA PDMS binary RVM and attribute files.
- Tries to match adjacent geometries to:
  - Avoid adding internal caps between adjacent shapes.
  - Align circumferential sample points between adjacent shapes.
- Triangulate primitive shapes with a prescribed error tolerance.
- Optionally merges groups using a prescribed list of groups.
- Exports geometry as Wavefront OBJ files
- Exports geometry as GLTF files
- Exports attributes as json.
- Exports database as .rev text files

## Usage

```
Usage: rvmparser [options] files                

Files with .rvm-suffix will be interpreted as a geometry files, and files with .txt or .att suffix
will be interpreted as attribute files. A rvm file typically has a matching attribute file.

Options:
  --keep-regex=<keep-regex>           Prune hierarchy by flattening node hierarchy that has names
                                      that do not match the regular expression. Note that the full
                                      name must match the regex, not just a part of the name, e.g.,
                                      the regex ^/.* will match all names that start with /.
  --keep-groups=filename.txt          Provide a list of group names to keep. Groups not itself or
                                      with a child in this list will be merged with the first
                                      parent that should be kept.
  --discard-groups=filename.txt       Provide a list of group names to discard, one name per line.
                                      Groups with its name in this list will be discarded along
                                      with its children. Default is no groups are discarded.
  --output-json=<filename.json>       Write hierarchy with attributes to a json file.
  --output-txt=<filename.txt>         Dump all group names to a text file.
  --output-rev=filename.rev           Write database as a text review file.
  --output-obj=<filenamestem>         Write geometry to an obj file. The suffices .obj and .mtl are
                                      added to the filenamestem.
  --output-gltf=<filename.gltf>       Write geometry into a GLTF file (pure JSON with buffers base64
             or <filename.glb>        encoded inline) or a GLB file (JSON with binary buffers in a
                                      GLB container). Type of file is specified by the suffix.
  --output-gltf-attributes=<bool>     Include rvm attributes in the extra member of nodes. Default
                                      value is true.
  --output-gltf-center=<bool>         Position the model at the bounding box center and store the
                                      position of this origin in the asset's extra field. This is
                                      useful if the model is so far away from the origin that float
                                      precision becomes an issue. Defaults value is false.
  --output-gltf-rotate-z-to-y=<bool>  Add an extra node below the root that adds a clockwise
                                      rotation of 90 degrees about the X axis such that the +Z axis
                                      will map to the +Y axis, which is the up-direction of GLTF-
                                      files. Default value is true.
  --output-gltf-merge-geos=<bool>     If true, all geometries below a node will be merged instead
                                      of having a dummy holder node to hold each geometry piece.
                                      This transform geometries into common frames, disable this to
                                      avoid that. Default value is true.
  --output-gltf-separate-cylinders=<bool>
                                      If true, straight pipe segments (cylinders attached directly
                                      to a group) are emitted as one mesh per segment, while all
                                      other geometry pieces of the same group and all child-group
                                      contents keep the normal merge behavior. This separates
                                      straight pipes without splitting fittings into primitive
                                      pieces. Default value is false.
  --output-gltf-split-level=<uint>    Specify a level in the hierarchy to split the output into
                                      multiple files, where 0 implies no split. Geometries and
                                      attributes below the split point are included in the first
                                      file, while subsequent files while have empty nodes just to
                                      represent the hierarchy. Default value is 0.
  --output-gltf-split-count=<uint>    When used together with --output-gltf-split-level, distribute
                                      the subtrees at the split level into N files using balanced
                                      bin-packing by geometry weight (vertex count), instead of one
                                      file per subtree. Also writes a {stem}.split.json manifest that
                                      records which subtrees ended up in which file. Default value
                                      is 0 (disabled, one file per subtree).
  --group-bounding-boxes              Include wireframe of boundingboxes of groups in output.
  --color-attribute=key               Specify which attributes that contain color, empty key
                                      implies that material id of group is used.
  --tolerance=value                   Tessellation tolerance, given in world frame. Default value
                                      is 0.1.
  --tessellation-strategy=<adaptive|fixed>
                                      Tessellation strategy for circular primitives (cylinders,
                                      tori, spheres, snouts, dishes).
                                        adaptive: segment count varies with radius (sagitta-based),
                                                  larger pipes get more segments. Original behavior.
                                        fixed:    all circular primitives use the same segment count
                                                  regardless of radius (Navisworks-style).
                                      Default value is fixed.
  --fixed-segments=<uint>             Number of segments for a full circle when using the 'fixed'
                                      tessellation strategy. Default value is 16.
  --cull-scale=value                  Cull objects smaller than cull-scale times tolerance. Set to
                                      a negative value to disable culling. Disabled by default.
```

### Straight-pipe separation mode

For PDMS pipeline models, the logical hierarchy is:

```
SITE > ZONE > PIPE > BRAN > elements
```

The recommended export for section extraction is:

```
rvmparser.exe \
  --output-gltf-merge-geos=true \
  --output-gltf-separate-cylinders=true \
  --output-gltf=output.glb input.rvm
```

With this combination, direct cylinder geometry in the BRAN-level container is emitted as
one independent mesh per straight-pipe segment. Fittings remain grouped and their internal
primitive geometry, including cylinders used by valves, flanges, tees, and elbows, remains
merged as one fitting mesh. The exporter uses the hierarchy relationship and the set of direct
geometry kinds; it does not require names such as `of` or `of BRANCH`.

`--output-gltf-merge-geos=false` remains available as the original primitive-level no-merge
mode. It is independent from `--output-gltf-separate-cylinders`; use `merge-geos=true` with
`separate-cylinders=true` when the goal is to split only straight pipes while keeping fittings
compact.


## Building from source

Clone the git repo, and update submodules
```
git submodule update --init --recursive
```
The submodule dependencies are:
- [libtess2](https://github.com/memononen/libtess2) is used to triangulate polygon more complex than quads.
- [rapidjson](https://github.com/Tencent/rapidjson/) is used to output attributes as JSON.

The project is just a few source-files, so it should be trivial to use with any build systems.


### Windows (Visual Studio)

Open `msvc15\rvmparser.sln` in visual studio and build the solution.


### Linux and MacOS (gcc or clang)

Enter the `make` directory and type `make`.

### Linux packages (x86_64 and arm64)

The repository includes a packaging script for Linux `x86_64` (amd64) and
`arm64` (aarch64). The arm64 package is cross-compiled from x86_64 Linux.
From the repository root, after installing the dependencies, run:

```
bash make/package-linux.sh
```

This creates:

```
dist/rvmparser-linux-x86_64.tar.gz
dist/rvmparser-linux-arm64.tar.gz
```

To build only one architecture, use `--arch x86_64` or `--arch arm64`.
The script requires the `libs/rapidjson` and `libs/libtess2` submodules:

```
git submodule update --init --recursive
```

On Ubuntu/Debian, install the compiler and packaging tools with:

```
sudo apt update
sudo apt install -y build-essential make tar g++-aarch64-linux-gnu
```

The native package needs `gcc`/`g++`; the arm64 package needs
`aarch64-linux-gnu-gcc`/`aarch64-linux-gnu-g++`. The script reports a missing
command or submodule before starting a build.


## See also
- [Plant Mock-Up Converter](https://github.com/benvautrin/pmuc).

## License

This application is available to anybody free of charge, under the terms of the MIT License (see LICENSE).
