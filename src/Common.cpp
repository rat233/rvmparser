#include "Common.h"
#include <cstdlib>
#include <cstdio>
#include <algorithm>
#include <cassert>
#include <cstring>

#ifdef _WIN32
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#endif

namespace {

  template<typename T>
  constexpr bool isPow2(T x)
  {
    return x != 0 && (x & (x - 1)) == 0;
  }


  uint64_t hash_uint64(uint64_t x)
  {
    x *= 0xff51afd7ed558ccd;
    x ^= x >> 32;
    return x;
  }

}

uint64_t fnv_1a(const char* bytes, size_t l)
{
  uint64_t hash = 0xcbf29ce484222325;
  for (size_t i = 0; i < l; i++) {
    hash = hash ^ bytes[i];
    hash = hash * 0x100000001B3;
  }
  return hash;
}


namespace {

  // Strict UTF-8 validation: every multi-byte sequence must be well formed
  // (correct continuation bytes, no overlong encodings, no surrogates,
  // no code points above U+10FFFF). Returns true if the whole buffer is
  // valid UTF-8.
  bool isValidUtf8(const uint8_t* p, size_t n)
  {
    size_t i = 0;
    bool sawNonAscii = false;
    while (i < n) {
      uint8_t b = p[i];
      if (b < 0x80) {
        i++;
        continue;
      }
      sawNonAscii = true;

      // Determine expected sequence length and minimal valid code point.
      size_t len;
      uint32_t cp;
      uint32_t minCp;
      if ((b & 0xE0) == 0xC0) {        // 110xxxxx
        len = 2; cp = b & 0x1F; minCp = 0x80;
      }
      else if ((b & 0xF0) == 0xE0) {   // 1110xxxx
        len = 3; cp = b & 0x0F; minCp = 0x800;
      }
      else if ((b & 0xF8) == 0xF0) {   // 11110xxx
        len = 4; cp = b & 0x07; minCp = 0x10000;
      }
      else {
        return false; // invalid lead byte (10xxxxxx or 11111xxx)
      }
      if (i + len > n) return false;   // truncated sequence

      for (size_t k = 1; k < len; k++) {
        uint8_t c = p[i + k];
        if ((c & 0xC0) != 0x80) return false;
        cp = (cp << 6) | (c & 0x3F);
      }
      if (cp < minCp) return false;                 // overlong encoding
      if (cp >= 0xD800 && cp <= 0xDFFF) return false; // UTF-16 surrogates
      if (cp > 0x10FFFF) return false;
      i += len;
    }
    // Pure ASCII buffers are trivially valid UTF-8; report them as UTF-8 too.
    (void)sawNonAscii;
    return true;
  }

}

TextEncoding detectTextEncoding(const void* ptr, size_t size)
{
  auto * p = (const uint8_t*)ptr;
  if (size >= 2) {
    if (p[0] == 0xFF && p[1] == 0xFE) return TextEncoding::Utf16Le;
    if (p[0] == 0xFE && p[1] == 0xFF) return TextEncoding::Utf16Be;
  }
  if (size >= 3 && p[0] == 0xEF && p[1] == 0xBB && p[2] == 0xBF) {
    return TextEncoding::Utf8;
  }
  return isValidUtf8(p, size) ? TextEncoding::Utf8 : TextEncoding::Ansi;
}

const char* textEncodingName(TextEncoding enc)
{
  switch (enc) {
  case TextEncoding::Utf8:    return "UTF-8";
  case TextEncoding::Ansi:    return "system ANSI (e.g. GBK/CP936)";
  case TextEncoding::Utf16Le: return "UTF-16LE";
  case TextEncoding::Utf16Be: return "UTF-16BE";
  }
  return "unknown";
}


bool toUtf8(TextEncoding enc, const char* a, const char* b, std::vector<char>& out)
{
  out.clear();
  if (a >= b) return true;

  if (enc == TextEncoding::Utf8) {
    out.assign(a, b);
    return true;
  }

#ifdef _WIN32
  // Determine the source code page for the Win32 conversion functions.
  UINT srcCp;
  switch (enc) {
  case TextEncoding::Ansi:    srcCp = CP_ACP;    break;
  case TextEncoding::Utf16Le: srcCp = 1200;      break;
  case TextEncoding::Utf16Be: srcCp = 1201;      break;
  default:                    return false;
  }

  const int srcLen = (int)(b - a);

  // Source -> UTF-16
  int wLen = MultiByteToWideChar(srcCp, MB_ERR_INVALID_CHARS, a, srcLen, nullptr, 0);
  if (wLen == 0) return false;
  std::vector<wchar_t> wide(wLen);
  if (MultiByteToWideChar(srcCp, MB_ERR_INVALID_CHARS, a, srcLen, wide.data(), wLen) == 0) {
    return false;
  }

  // UTF-16 -> UTF-8
  int u8Len = WideCharToMultiByte(CP_UTF8, 0, wide.data(), wLen, nullptr, 0, nullptr, nullptr);
  if (u8Len == 0) return false;
  out.resize(u8Len);
  if (WideCharToMultiByte(CP_UTF8, 0, wide.data(), wLen, out.data(), u8Len, nullptr, nullptr) == 0) {
    out.clear();
    return false;
  }
  return true;
#else
  // No conversion available on this platform; pass the bytes through unchanged.
  out.assign(a, b);
  return true;
#endif
}


void* xmalloc(size_t size)
{
  auto rv = malloc(size);
  if (rv != nullptr) return rv;

  fprintf(stderr, "Failed to allocate memory.");
  exit(-1);
}

void* xcalloc(size_t count, size_t size)
{
  auto rv = calloc(count, size);
  if (rv != nullptr) return rv;

  fprintf(stderr, "Failed to allocate memory.");
  exit(-1);
}

void* xrealloc(void* ptr, size_t size)
{
  auto * rv = realloc(ptr, size);
  if (rv != nullptr) return rv;

  fprintf(stderr, "Failed to allocate memory.");
  exit(-1);
}


void BufferBase::free()
{
  if (ptr) ::free(ptr - sizeof(size_t));
}

void* Arena::alloc(size_t bytes)
{
  const size_t pageSize = 1024 * 1024;

  if (bytes == 0) return nullptr;

  auto padded = (bytes + 7) & ~7;

  if (size < fill + padded) {
    fill = sizeof(uint8_t*);
    size = std::max(pageSize, fill + padded);

    auto * page = (uint8_t*)xmalloc(size);
    *(uint8_t**)page = nullptr;

    if (first == nullptr) {
      first = page;
      curr = page;
    }
    else {
      *(uint8_t**)curr = page; // update next
      curr = page;
    }
  }

  assert(first != nullptr);
  assert(curr != nullptr);
  assert(*(uint8_t**)curr == nullptr);
  assert(fill + padded <= size);

  auto * rv = curr + fill;
  fill += padded;
  return rv;
}

void* Arena::dup(const void* src, size_t bytes)
{
  auto * dst = alloc(bytes);
  std::memcpy(dst, src, bytes);
  return dst;
}


void Arena::clear()
{
  auto * c = first;
  while (c != nullptr) {
    auto * n = *(uint8_t**)c;
    free(c);
    c = n;
  }
  first = nullptr;
  curr = nullptr;
  fill = 0;
  size = 0;
}

Map::~Map()
{
  free(keys);
  free(vals);
}

void Map::clear()
{
  for (unsigned i = 0; i < capacity; i++) {
    keys[i] = 0;
    vals[i] = 0;
  }
  fill = 0;
}

bool Map::get(uint64_t& val, uint64_t key)
{
  assert(key != 0);
  if (fill == 0) return false;

  auto mask = capacity - 1;
  for (auto i = size_t(hash_uint64(key)); true ; i++) { // linear probing
    i = i & mask;
    if (keys[i] == key) {
      val = vals[i];
      return true;
    }
    else if (keys[i] == 0) {
      return false;
    }
  }
}

uint64_t Map::get(uint64_t key)
{
  uint64_t rv = 0;
  get(rv, key);
  return rv;
}


void Map::insert(uint64_t key, uint64_t value)
{
  assert(key != 0);     // null is used to denote no-key
  //assert(value != 0);   // null value is used to denote not found

  if (capacity <= 2 * fill) {
    auto old_capacity = capacity;
    auto old_keys = keys;
    auto old_vals = vals;

    fill = 0;
    capacity = capacity ? 2 * capacity : 16;
    keys = (uint64_t*)xcalloc(capacity, sizeof(uint64_t));
    vals = (uint64_t*)xmalloc(capacity * sizeof(uint64_t));

    unsigned g = 0;
    for (size_t i = 0; i < old_capacity; i++) {
      if (old_keys[i]) {
        insert(old_keys[i], old_vals[i]);
        g++;
      }
    }

    free(old_keys);
    free(old_vals);
  }

  assert(isPow2(capacity));
  auto mask = capacity - 1;
  for (auto i = size_t(hash_uint64(key)); true; i++) { // linear probing
    i = i & mask;
    if (keys[i] == key) {
      vals[i] = value;
      break;
    }
    else if (keys[i] == 0) {
      keys[i] = key;
      vals[i] = value;
      fill++;
      break;
    }
  }

}

namespace {

  struct StringHeader
  {
    StringHeader* next;
    size_t length;
    char string[1];
  };

}

const char* StringInterning::intern(const char* str)
{
  return intern(str, str + strlen(str));
}

const char* StringInterning::intern(const char* a, const char* b)
{
  assert(a <= b);
  const size_t length = b - a;
  uint64_t hash = fnv_1a(a, length);
  hash = hash ? hash : 1;

  auto * intern = (StringHeader*)map.get(hash);
  for (auto * it = intern; it != nullptr; it = it->next) {
    if (it->length == length) {
      if (strncmp(it->string, a, length) == 0) {
        return it->string;
      }
    }
  }

  auto * newIntern = (StringHeader*)arena.alloc(sizeof(StringHeader) + length);
  newIntern->next = intern;
  newIntern->length = length;
  std::memcpy(newIntern->string, a, length);
  newIntern->string[length] = '\0';
  map.insert(hash, uint64_t(newIntern));
  return newIntern->string;
}
