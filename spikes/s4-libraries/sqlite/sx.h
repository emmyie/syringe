/* The only interface between SQLite and the rest of the program. Databases and
 * statements are numbers that the shim looks up, so a stale or made-up one gives an
 * error instead of touching freed memory. C keeps no pointer into the caller's memory:
 * everything bound is copied. One thread only. */
#ifndef SX_H
#define SX_H
#include <stddef.h>
#include <stdint.h>

enum { SX_OK = 0, SX_ERROR = 1, SX_MISUSE = 21, SX_ROW = 100, SX_DONE = 101 };

typedef struct {
    uint32_t busy_ms;
    uint8_t create;     /* make the file if it is missing */
    uint8_t wal;        /* write-ahead log */
    uint8_t durability; /* PRAGMA synchronous: 0 off, 1 normal, 2 full */
    uint8_t reserved;
    uint64_t max_value_bytes; /* 0 keeps SQLite's limit */
} sx_options;

typedef struct {
    int32_t code;     /* the last result, with SQLite's extended codes */
    int32_t os_errno;
    int64_t changes;
    int64_t last_rowid;
    uint32_t page_size;
    uint32_t page_count;
    uint8_t defensive; /* these five are read back from SQLite, not remembered */
    uint8_t trusted_schema;
    uint8_t wal;
    uint8_t durability;
    uint8_t cell_size_check;
    uint8_t in_transaction;
    uint16_t reserved;
} sx_info;

#define SX_AT(type, field, offset) _Static_assert(offsetof(type, field) == (offset), #type "." #field)
_Static_assert(sizeof(sx_options) == 16, "sx_options size");
SX_AT(sx_options, busy_ms, 0); SX_AT(sx_options, create, 4); SX_AT(sx_options, wal, 5);
SX_AT(sx_options, durability, 6); SX_AT(sx_options, reserved, 7);
SX_AT(sx_options, max_value_bytes, 8);
_Static_assert(sizeof(sx_info) == 40, "sx_info size");
SX_AT(sx_info, code, 0); SX_AT(sx_info, os_errno, 4); SX_AT(sx_info, changes, 8);
SX_AT(sx_info, last_rowid, 16); SX_AT(sx_info, page_size, 24); SX_AT(sx_info, page_count, 28);
SX_AT(sx_info, defensive, 32); SX_AT(sx_info, trusted_schema, 33); SX_AT(sx_info, wal, 34);
SX_AT(sx_info, durability, 35); SX_AT(sx_info, cell_size_check, 36);
SX_AT(sx_info, in_transaction, 37); SX_AT(sx_info, reserved, 38);

int32_t sx_open(const uint8_t *path, size_t len, const sx_options *options, uint64_t *db);
int32_t sx_close(uint64_t db);
int32_t sx_exec(uint64_t db, const uint8_t *sql, size_t len);
/* Exactly one statement. */
int32_t sx_prepare(uint64_t db, const uint8_t *sql, size_t len, uint64_t *statement);
int32_t sx_finalize(uint64_t statement);
int32_t sx_reset(uint64_t statement);
int32_t sx_bind_int(uint64_t statement, uint32_t index, int64_t value);
int32_t sx_bind_float(uint64_t statement, uint32_t index, double value);
int32_t sx_bind_blob(uint64_t statement, uint32_t index, const uint8_t *data, size_t len);
int32_t sx_bind_text(uint64_t statement, uint32_t index, const uint8_t *data, size_t len);
int32_t sx_step(uint64_t statement);
uint32_t sx_column_type(uint64_t statement, uint32_t column); /* 1 int 2 float 3 text 4 blob 5 null */
int64_t sx_column_int(uint64_t statement, uint32_t column);
double sx_column_float(uint64_t statement, uint32_t column);
/* Copies at most cap bytes of a blob or text and returns its whole length. */
uint64_t sx_column_bytes(uint64_t statement, uint32_t column, uint8_t *out, size_t cap);
int32_t sx_get_info(uint64_t db, sx_info *out);
size_t sx_message(uint64_t db, uint8_t *out, size_t cap);
size_t sx_version(uint8_t *out, size_t cap);

/* Tests only. sx_test_direct() is a function SQLite must not run from inside a schema. */
int32_t sx_test_register(uint64_t db);
void sx_test_fill(sx_info *out, uint64_t seed);
uint32_t sx_test_check(const sx_options *options, uint64_t seed);
#endif
