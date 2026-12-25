/* Flat records of what libdwarf reads. main.blood declares the same layout in Blood. */
#ifndef S7DW_SHIM_H
#define S7DW_SHIM_H
#include <stddef.h>
#include <stdint.h>

enum { S7_CU = 1, S7_DIE, S7_RANGE, S7_TYPE, S7_LOC, S7_OP, S7_CONST, S7_LINE, S7_ERROR, S7_DECL };

typedef struct {
    uint32_t kind, tag, depth, flags;
    uint64_t a, b, c;
    uint32_t name, file; /* offsets into the string pool; 0 is the empty string */
} s7_rec;

_Static_assert(sizeof(s7_rec) == 48, "record size");
_Static_assert(offsetof(s7_rec, kind) == 0, "kind");
_Static_assert(offsetof(s7_rec, tag) == 4, "tag");
_Static_assert(offsetof(s7_rec, depth) == 8, "depth");
_Static_assert(offsetof(s7_rec, flags) == 12, "flags");
_Static_assert(offsetof(s7_rec, a) == 16, "a");
_Static_assert(offsetof(s7_rec, b) == 24, "b");
_Static_assert(offsetof(s7_rec, c) == 32, "c");
_Static_assert(offsetof(s7_rec, name) == 40, "name");
_Static_assert(offsetof(s7_rec, file) == 44, "file");

typedef struct s7_file s7_file;

/* dwp may be empty. Never returns records pointing into libdwarf: everything is copied. */
s7_file *s7dw_open(const uint8_t *path, size_t path_len, const uint8_t *dwp, size_t dwp_len);
uint64_t s7dw_count(const s7_file *f);
uint8_t s7dw_record(const s7_file *f, uint64_t index, s7_rec *out);
size_t s7dw_string(const s7_file *f, uint32_t offset, uint8_t *out, size_t cap);
void s7dw_close(s7_file *f);
void s7dw_sentinel(s7_rec *out);
#endif
