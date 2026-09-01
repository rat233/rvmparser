#include <cstring>
#include <cstdio>
#include <cstdlib>
#include <cassert>
#include <vector>

#include "Parser.h"
#include "Store.h"

namespace {

  struct StackItem
  {
    const char* id;
    Node* group;
  };

  struct Context
  {
    Store* store;
    Logger logger;
    const char* headerInfo = nullptr; //Header Information
    char* buf;
    size_t buf_size;
    unsigned line;
    unsigned spaces;
    unsigned tabs;

    StackItem* stack = nullptr;
    unsigned stack_p = 0;
    unsigned stack_c = 0;

    bool create;

    // Detected text encoding of the ATT file. Names and values are converted
    // to UTF-8 before interning so they match the (UTF-8) names read from RVM.
    TextEncoding encoding = TextEncoding::Utf8;
    std::vector<char> convBuf;

    // Lenient-mode diagnostics counters (reported once at the end).
    unsigned extraEnds = 0;           // END-tags without a matching NEW
    unsigned droppedAttributes = 0;   // attributes outside any NEW-block
    unsigned badLines = 0;            // lines without ':=' that were skipped
    unsigned headersSeen = 1;         // CADC_Attributes_File headers encountered
  };

  // Intern a text range, converting it to UTF-8 first when the file is not
  // UTF-8 encoded. This is what makes ATT group names compare equal to the
  // UTF-8 names interned from the RVM file.
  const char* internText(Context* ctx, const char* a, const char* b)
  {
    if (ctx->encoding == TextEncoding::Utf8) {
      return ctx->store->strings.intern(a, b);
    }
    // Fast path: pure-ASCII ranges need no conversion regardless of the file
    // encoding. This covers the vast majority of ATT strings (keys, ASCII
    // values, plain names) and avoids an expensive Win32 round-trip per string.
    bool hasNonAscii = false;
    for (const char* q = a; q < b; q++) {
      if ((unsigned char)*q >= 0x80) { hasNonAscii = true; break; }
    }
    if (!hasNonAscii) {
      return ctx->store->strings.intern(a, b);
    }
    if (toUtf8(ctx->encoding, a, b, ctx->convBuf)) {
      return ctx->store->strings.intern(ctx->convBuf.data(),
                                        ctx->convBuf.data() + ctx->convBuf.size());
    }
    // Conversion failed; fall back to the raw bytes.
    return ctx->store->strings.intern(a, b);
  }

  bool handleNew(Context* ctx, const char* id_a, const char* id_b)
  {
    if (ctx->stack_c <= ctx->stack_p + 1) {
      ctx->stack_c = 2 * ctx->stack_c;
      ctx->stack = (StackItem*)xrealloc(ctx->stack, sizeof(StackItem) * ctx->stack_c);
    }

    auto * id = internText(ctx, id_a, id_b);

    Node * group = nullptr;
    if (ctx->stack_p == 0) {

      if (id != ctx->headerInfo) {
        group = ctx->store->findRootGroup(id);
        if (ctx->create && group == nullptr) {
          auto * model = ctx->store->getDefaultModel();
          group = ctx->store->newNode(model, Node::Kind::Group);
          group->group.name = id;
          //ctx->logger(1, "@%d: Failed to find root group '%s' id=%p", ctx->line, id, id);
        }
      }
    }
    else {

      auto * parent = ctx->stack[ctx->stack_p - 1].group;
      if (parent) {
        for (auto * child = parent->children.first; child; child = child->next) {
          if (child->group.name == id) {
            group = child;
            break;
          }
        }
      }
      if (ctx->create && group == nullptr) {
        group = ctx->store->newNode(parent, Node::Kind::Group);
        group->group.name = id;
        //ctx->logger(1, "@%d: Failed to find child group '%s' id=%p", ctx->line, id, id);
      }
    }

    //ctx->logger(0, "@%d: new '%s'", ctx->line, id);
    assert(id);
    ctx->stack[ctx->stack_p++] = { id, group };
    return true;
  }

  bool handleEnd(Context* ctx)
  {
    if (ctx->stack_p == 0) {
      // PDMS form exports may contain extra END-tags closing ancestor levels
      // that were never opened with NEW (e.g. concatenated per-element exports).
      // Ignore them instead of aborting so the rest of the file stays readable.
      if (ctx->extraEnds == 0) {
        ctx->logger(1, "@%d: More END-tags than NEW-tags, ignoring extra END-tags.", ctx->line);
      }
      ctx->extraEnds++;
      return true;
    }
    //ctx->logger(0, "@%d: end", ctx->line);
    ctx->stack_p--;
    return true;
  }

  bool handleAttribute(Context* ctx, const char* key_a, const char* key_b, const char* value_a, const char* value_b)
  {
    if (ctx->stack_p == 0) {
      // Attribute outside any NEW-block (corrupt region). There is no group to
      // attach it to, so drop it (equivalent to an empty value) and keep going.
      if (ctx->droppedAttributes == 0) {
        ctx->logger(1, "@%d: Attribute outside any NEW-block, skipping.", ctx->line);
      }
      ctx->droppedAttributes++;
      return true;
    }
    auto * grp = ctx->stack[ctx->stack_p - 1].group;
    if (grp == nullptr) return true; // Inside skipped group like headerinfo

    auto * key = internText(ctx, key_a, key_b);
    auto * att = ctx->store->getAttribute(grp, key);
    if (att == nullptr) {
      att = ctx->store->newAttribute(grp, key);
    }
    att->val = internText(ctx, value_a, value_b);

    //ctx->logger(0, "@%d: att ('%s', '%s')", ctx->line, key, value);
    return true;
  }


  const char* getEndOfLine(const char* p, const char* end)
  {
    while (p < end && (*p != '\n' && *p != '\r'))  p++;
    return p;
  }

  const char* skipEndOfLine(const char* p, const char* end)
  {
    while (p < end && (*p == '\n' || *p == '\r'))  p++;
    return p;
  }

  const char* skipSpace(const char* p, const char* end)
  {
    while (p < end && (*p == ' ' || *p == '\t'))  p++;
    return p;
  }

  const char * reverseSkipSpace(const char* start, const char* p)
  {
    while (start < p && (p[-1] == ' ' || p[-1] == '\t')) p--;
    return p;
  }

  const char* parseIndentation(unsigned & spaces, unsigned & tabs, const char* p, const char* end)
  {
    spaces = 0;
    tabs = 0;
    for (; p < end; p++) {
      if (*p == ' ') spaces++;
      else if (*p == '\t') tabs++;
      else break;
    }
    return p;
  }

  const char* findAssign(const char* p, const char* end)
  {
    for (; p < end; p++) {
      if (*p == '\r' || *p == '\n') return p;
      if (p+1 < end && (p[0] == ':' && p[1] == '=')) return p; 
    }
    return p;
  }

  const char* findSep(const char* p, const char* end)
  {
    for (; p < end; p++) {
      if (*p == '\r' || *p == '\n') return p;
      if (p + 4 < end && (p[0] == '&' && p[1] == 'e' && p[2] == 'n' && p[3] == 'd' && p[4] == '&')) return p;
    }
    return p;
  }

  bool matchNew(const char* p, const char* end)
  {
    return (p + 3 < end) && p[0] == 'N' && p[1] == 'E' && p[2] == 'W' && (p[3] == ' ' || p[3] == '\t');
  }

  bool matchEnd(const char* p, const char* end)
  {
    return (p + 2 < end) && p[0] == 'E' && p[1] == 'N' && p[2] == 'D';
  }

  // PDMS form exports are frequently concatenated, so additional
  // "CADC_Attributes_File v1.0 ..." header lines can appear mid-file.
  bool matchHeader(const char* p, const char* end)
  {
    static const char sig[] = "CADC_Attributes_File";
    const size_t n = sizeof(sig) - 1;
    return (size_t)(end - p) >= n && memcmp(p, sig, n) == 0;
  }


}


bool parseAtt(class Store* store, Logger logger, const void * ptr, size_t size, bool create)
{
  char buf[1024];
  Context ctx = { store, logger, store->strings.intern("Header Information"), buf, sizeof(buf) };

  // Detect the text encoding of the ATT file. PDMS form exports on Chinese
  // Windows are typically GBK while RVM files are UTF-8; converting names to
  // UTF-8 before interning keeps group-name matching working.
  ctx.encoding = detectTextEncoding(ptr, size);
  if (ctx.encoding != TextEncoding::Utf8) {
    logger(0, "ATT encoding detected as %s, converting strings to UTF-8.", textEncodingName(ctx.encoding));
  }

  ctx.stack_c = 1024;
  ctx.stack = (StackItem*)xmalloc(sizeof(StackItem) * ctx.stack_c);
  ctx.create = create;

  auto * p = (const char*)(ptr);
  auto * end = p + size;
  p = getEndOfLine(p, end);
  p = skipEndOfLine(p, end);

  for (ctx.line = 1; p < end; ctx.line++) {
    p = parseIndentation(ctx.spaces, ctx.tabs, p, end);
    if (p >= end) break; // trailing whitespace at EOF

    if (matchHeader(p, end)) {
      // Concatenated PDMS form export: a new CADC_Attributes_File section
      // starts here. Reset the group stack so this section is parsed as a
      // fresh root scope instead of corrupting the current nesting.
      ctx.headersSeen++;
      ctx.stack_p = 0;
      p = getEndOfLine(p, end);
    }
    else if (matchNew(p, end)) {
      auto * a = skipSpace(p + 4, end);
      p = getEndOfLine(a, end);
      if (!handleNew(&ctx, a, reverseSkipSpace(a, p))) goto error;
    }
    else if (matchEnd(p, end)) {
      if (!handleEnd(&ctx)) goto error;
      p = getEndOfLine(p, end);
    }
    else {
      while (true) {
        auto * key_a = p;
        p = findAssign(p, end);
        if (p == end || p[0] != ':') {
          // Line without a ':=' assignment (corrupt or stray text).
          // Skip it and keep parsing the rest of the file.
          if (ctx.badLines == 0) {
            logger(1, "@%d: Failed to find ':=' token, skipping line.", ctx.line);
          }
          ctx.badLines++;
          p = getEndOfLine(p, end);
          break;
        }
        auto * key_b = reverseSkipSpace(key_a, p);
        p = skipSpace(p + 2, end);

        auto * value_a = p;
        p = findSep(p, end);
        auto * value_b = reverseSkipSpace(value_a, p);
        if (2 <= (value_b-value_a) && value_a[0] == '\'' && value_b[-1] == '\'') {
          value_a++;
          value_b--;
        }
        if (!handleAttribute(&ctx, key_a, key_b, value_a, value_b)) goto error;

        if (p + 5 < end && p[0] == '&') {
          p = skipSpace(p + 5, end);
        }
        else {
          break;
        }
      }
    }
    if ((p < end) && (*p != '\n' && *p != '\r')) {
      // e.g. a truncated '&end&' separator; recover by skipping the remainder.
      logger(1, "@%d: Line scanning did not terminate at end of line, skipping remainder.", ctx.line);
      p = getEndOfLine(p, end);
    }
    p = skipEndOfLine(p, end);
  }

  if (ctx.stack_p != 0) {
    // Truncated file or missing END-tags: keep what was parsed so far.
    logger(1, "@%d: More NEW-tags than END-tags (%u unclosed at EOF), file may be truncated.", ctx.line, ctx.stack_p);
  }

  if (ctx.extraEnds || ctx.droppedAttributes || ctx.badLines || ctx.headersSeen > 1) {
    logger(1, "ATT lenient parse: %u concatenated headers, %u extra END-tags ignored, %u attributes dropped, %u malformed lines skipped.",
           ctx.headersSeen, ctx.extraEnds, ctx.droppedAttributes, ctx.badLines);
  }

  free(ctx.stack);
  store->updateCounts();
  return true;

error:
  free(ctx.stack);
  store->updateCounts();
  return false;
}
