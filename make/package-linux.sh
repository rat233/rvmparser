#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
MAKE_DIR="$ROOT_DIR/make"
OUT_DIR="${OUT_DIR:-$ROOT_DIR/dist}"
ARCH="all"
JOBS="${JOBS:-}"

usage() {
  cat <<'EOF'
Usage: package-linux.sh [options]

Build and package the Linux executable for x86_64 and/or arm64.

Options:
  --arch <all|x86_64|arm64>  Target architecture (default: all)
  --output-dir <directory>  Directory for tar.gz packages
  --jobs <number>           Parallel compile jobs
  -h, --help                Show this help

Environment overrides:
  X86_64_CC, X86_64_CXX    Native x86_64 compiler commands
  ARM64_CC, ARM64_CXX      arm64 cross-compiler commands
  OUT_DIR, JOBS             Same as the matching options

The arm64 build expects aarch64-linux-gnu-gcc and aarch64-linux-gnu-g++
(or the commands supplied through ARM64_CC and ARM64_CXX).
EOF
}

require_command() {
  if ! command -v "$1" >/dev/null 2>&1; then
    printf 'Missing required command: %s\n' "$1" >&2
    exit 2
  fi
}

require_file() {
  if [[ ! -f "$1" ]]; then
    printf 'Missing required file: %s\n' "$1" >&2
    printf 'Run: git submodule update --init --recursive\n' >&2
    exit 2
  fi
}

while (($# > 0)); do
  case "$1" in
    --arch)
      if (($# < 2)); then
        printf '%s\n' '--arch requires all, x86_64, or arm64' >&2
        exit 2
      fi
      ARCH="$2"
      shift 2
      ;;
    --output-dir)
      if (($# < 2)); then
        printf '%s\n' '--output-dir requires a directory' >&2
        exit 2
      fi
      OUT_DIR="$2"
      shift 2
      ;;
    --jobs)
      if (($# < 2)); then
        printf '%s\n' '--jobs requires a positive number' >&2
        exit 2
      fi
      JOBS="$2"
      shift 2
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      printf 'Unknown option: %s\n' "$1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

case "$ARCH" in
  all|x86_64|arm64) ;;
  *)
    printf 'Unsupported architecture: %s\n' "$ARCH" >&2
    exit 2
    ;;
esac

require_command make
require_command tar
require_file "$ROOT_DIR/libs/rapidjson/include/rapidjson/document.h"
require_file "$ROOT_DIR/libs/libtess2/Include/tesselator.h"

if [[ -z "$JOBS" ]]; then
  if command -v nproc >/dev/null 2>&1; then
    JOBS="$(nproc)"
  else
    JOBS=1
  fi
fi

if ! [[ "$JOBS" =~ ^[1-9][0-9]*$ ]]; then
  printf 'Invalid jobs value: %s\n' "$JOBS" >&2
  exit 2
fi

mkdir -p "$OUT_DIR"

build_package() {
  local target="$1"
  local cc
  local cxx
  local archive
  local staging
  local cflags
  local cxxflags
  local ccflags

  case "$target" in
    x86_64)
      cc="${X86_64_CC:-gcc}"
      cxx="${X86_64_CXX:-g++}"
      archive="$OUT_DIR/rvmparser-linux-x86_64.tar.gz"
      ;;
    arm64)
      cc="${ARM64_CC:-aarch64-linux-gnu-gcc}"
      cxx="${ARM64_CXX:-aarch64-linux-gnu-g++}"
      archive="$OUT_DIR/rvmparser-linux-arm64.tar.gz"
      ;;
  esac

  require_command "$cc"
  require_command "$cxx"

  printf '\n==> Building %s with %s / %s\n' "$target" "$cc" "$cxx"
  cflags="${CFLAGS:-}"
  ccflags="${CCFLAGS:-} -fms-extensions"
  cxxflags="${CXXFLAGS:-} -fms-extensions"

  make -C "$MAKE_DIR" clean
  make -C "$MAKE_DIR" -j"$JOBS" \
    CC="$cc" \
    CXX="$cxx" \
    CCFLAGS="$ccflags" \
    CFLAGS="$cflags" \
    CXXFLAGS="$cxxflags"

  staging="$OUT_DIR/.rvmparser-linux-$target"
  rm -rf "$staging"
  mkdir -p "$staging"
  install -m 0755 "$MAKE_DIR/rvmparser" "$staging/rvmparser"
  install -m 0644 "$ROOT_DIR/README.md" "$staging/README.md"
  install -m 0644 "$ROOT_DIR/LICENSE" "$staging/LICENSE"
  printf 'rvmparser Linux package\narchitecture=%s\ncompiler=%s\n' "$target" "$cxx" > "$staging/BUILD-INFO.txt"

  rm -f "$archive"
  tar -C "$staging" -czf "$archive" rvmparser README.md LICENSE BUILD-INFO.txt
  rm -rf "$staging"
  printf 'Created %s\n' "$archive"
}

case "$ARCH" in
  all)
    build_package x86_64
    build_package arm64
    ;;
  x86_64|arm64)
    build_package "$ARCH"
    ;;
esac

printf '\nPackages in %s:\n' "$OUT_DIR"
find "$OUT_DIR" -maxdepth 1 -type f -name 'rvmparser-linux-*.tar.gz' -printf '  %f\n' | sort
