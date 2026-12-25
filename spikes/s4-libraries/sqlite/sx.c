#include "sx.h"
#include "sqlite3.h"
#include <stdio.h>
#include <string.h>

#define DATABASES 16
#define STATEMENTS 64

static struct slot_db { sqlite3 *db; uint32_t generation; int32_t last; } databases[DATABASES];
static struct slot_st { sqlite3_stmt *st; uint64_t owner; uint32_t generation; } statements[STATEMENTS];

static struct slot_db *db_of(uint64_t handle)
{
    uint32_t i = (uint32_t)handle;
    if (i == 0 || i > DATABASES) return NULL;
    struct slot_db *s = &databases[i - 1];
    return s->db && s->generation == (uint32_t)(handle >> 32) ? s : NULL;
}

static struct slot_st *st_of(uint64_t handle)
{
    uint32_t i = (uint32_t)handle;
    if (i == 0 || i > STATEMENTS) return NULL;
    struct slot_st *s = &statements[i - 1];
    return s->st && s->generation == (uint32_t)(handle >> 32) ? s : NULL;
}

static int32_t note(uint64_t db, int rc)
{
    struct slot_db *s = db_of(db);
    if (s) s->last = rc;
    return rc;
}

static int pragma_int(sqlite3 *db, const char *sql, int64_t *out)
{
    sqlite3_stmt *st = NULL;
    int rc = sqlite3_prepare_v2(db, sql, -1, &st, NULL);
    if (rc == SQLITE_OK) {
        rc = sqlite3_step(st);
        if (rc == SQLITE_ROW) *out = sqlite3_column_int64(st, 0), rc = SQLITE_OK;
        else if (rc == SQLITE_DONE) rc = SQLITE_ERROR;
    }
    sqlite3_finalize(st);
    return rc;
}

static int configure(sqlite3 *db, const sx_options *o)
{
    int rc;
    if ((rc = sqlite3_db_config(db, SQLITE_DBCONFIG_DEFENSIVE, 1, NULL))) return rc;
    if ((rc = sqlite3_db_config(db, SQLITE_DBCONFIG_TRUSTED_SCHEMA, 0, NULL))) return rc;
    sqlite3_busy_timeout(db, o->busy_ms > 600000 ? 600000 : (int)o->busy_ms);
    if (o->max_value_bytes && o->max_value_bytes < 0x7fffffffu)
        sqlite3_limit(db, SQLITE_LIMIT_LENGTH, (int)o->max_value_bytes);
    if ((rc = sqlite3_exec(db, "PRAGMA cell_size_check=ON; PRAGMA mmap_size=0;", 0, 0, 0))) return rc;
    if (o->wal && (rc = sqlite3_exec(db, "PRAGMA journal_mode=WAL;", 0, 0, 0))) return rc;
    char sql[40];
    snprintf(sql, sizeof sql, "PRAGMA synchronous=%d;", o->durability > 2 ? 2 : o->durability);
    if ((rc = sqlite3_exec(db, sql, 0, 0, 0))) return rc;
    /* Read the schema now, so that a file that is not a database is refused here. */
    int64_t version;
    return pragma_int(db, "PRAGMA schema_version", &version);
}

int32_t sx_open(const uint8_t *path, size_t len, const sx_options *options, uint64_t *out)
{
    char name[4096];
    *out = 0;
    if (len == 0 || len >= sizeof name || memchr(path, 0, len)) return SX_MISUSE;
    /* Only a plain path: no URI, no ":memory:", nothing relative that starts like either. */
    if (path[0] == ':' || (len >= 5 && !memcmp(path, "file:", 5))) return SX_MISUSE;
    memcpy(name, path, len);
    name[len] = 0;
    unsigned i = 0;
    while (i < DATABASES && databases[i].db) i++;
    if (i == DATABASES) return SX_MISUSE;
    sqlite3 *db = NULL;
    int flags = SQLITE_OPEN_READWRITE | SQLITE_OPEN_NOFOLLOW | SQLITE_OPEN_EXRESCODE
              | (options->create ? SQLITE_OPEN_CREATE : 0);
    int rc = sqlite3_open_v2(name, &db, flags, NULL);
    if (rc == SQLITE_OK) rc = configure(db, options);
    if (rc != SQLITE_OK) {
        sqlite3_close(db);
        return rc;
    }
    databases[i].db = db;
    databases[i].generation++;
    databases[i].last = 0;
    *out = (uint64_t)databases[i].generation << 32 | (i + 1);
    return SX_OK;
}

int32_t sx_close(uint64_t db)
{
    struct slot_db *s = db_of(db);
    if (!s) return SX_MISUSE;
    for (unsigned i = 0; i < STATEMENTS; i++)
        if (statements[i].st && statements[i].owner == db) {
            sqlite3_finalize(statements[i].st);
            statements[i].st = NULL;
        }
    int rc = sqlite3_close(s->db);
    if (rc == SQLITE_OK) s->db = NULL;
    return rc;
}

int32_t sx_exec(uint64_t db, const uint8_t *sql, size_t len)
{
    struct slot_db *s = db_of(db);
    if (!s || len > 1000000 || memchr(sql, 0, len)) return SX_MISUSE;
    int rc = SQLITE_OK;
    const char *at = (const char *)sql, *end = at + len;
    while (at < end && rc == SQLITE_OK) {
        sqlite3_stmt *st = NULL;
        rc = sqlite3_prepare_v2(s->db, at, (int)(end - at), &st, &at);
        if (rc != SQLITE_OK || !st) break;
        do rc = sqlite3_step(st); while (rc == SQLITE_ROW);
        rc = rc == SQLITE_DONE ? (sqlite3_finalize(st), SQLITE_OK) : sqlite3_finalize(st);
    }
    return note(db, rc);
}

int32_t sx_prepare(uint64_t db, const uint8_t *sql, size_t len, uint64_t *out)
{
    *out = 0;
    struct slot_db *s = db_of(db);
    if (!s || len == 0 || len > 1000000 || memchr(sql, 0, len)) return SX_MISUSE;
    unsigned i = 0;
    while (i < STATEMENTS && statements[i].st) i++;
    if (i == STATEMENTS) return SX_MISUSE;
    sqlite3_stmt *st = NULL;
    const char *tail = NULL;
    int rc = sqlite3_prepare_v2(s->db, (const char *)sql, (int)len, &st, &tail);
    if (rc != SQLITE_OK) return note(db, rc);
    for (; tail < (const char *)sql + len; tail++)
        if (*tail != ' ' && *tail != '\n' && *tail != ';') rc = SX_MISUSE;
    if (!st || rc != SQLITE_OK) {
        sqlite3_finalize(st);
        return note(db, SX_MISUSE);
    }
    statements[i].st = st;
    statements[i].owner = db;
    statements[i].generation++;
    *out = (uint64_t)statements[i].generation << 32 | (i + 1);
    return SX_OK;
}

int32_t sx_finalize(uint64_t statement)
{
    struct slot_st *s = st_of(statement);
    if (!s) return SX_MISUSE;
    int rc = sqlite3_finalize(s->st);
    s->st = NULL;
    return rc;
}

int32_t sx_reset(uint64_t statement)
{
    struct slot_st *s = st_of(statement);
    if (!s) return SX_MISUSE;
    sqlite3_clear_bindings(s->st);
    return sqlite3_reset(s->st);
}

#define BIND(call) struct slot_st *s = st_of(statement); \
    if (!s || index > 32766) return SX_MISUSE; \
    return note(s->owner, call)

int32_t sx_bind_int(uint64_t statement, uint32_t index, int64_t value)
{
    BIND(sqlite3_bind_int64(s->st, (int)index, value));
}

int32_t sx_bind_float(uint64_t statement, uint32_t index, double value)
{
    BIND(sqlite3_bind_double(s->st, (int)index, value));
}

int32_t sx_bind_blob(uint64_t statement, uint32_t index, const uint8_t *data, size_t len)
{
    /* A null pointer would bind NULL, and an empty slice may have one. */
    BIND(len == 0 ? sqlite3_bind_zeroblob(s->st, (int)index, 0)
                  : sqlite3_bind_blob64(s->st, (int)index, data, len, SQLITE_TRANSIENT));
}

int32_t sx_bind_text(uint64_t statement, uint32_t index, const uint8_t *data, size_t len)
{
    BIND(sqlite3_bind_text64(s->st, (int)index, len ? (const char *)data : "", len,
                             SQLITE_TRANSIENT, SQLITE_UTF8));
}

int32_t sx_step(uint64_t statement)
{
    struct slot_st *s = st_of(statement);
    if (!s) return SX_MISUSE;
    return note(s->owner, sqlite3_step(s->st));
}

/* sqlite3_column_* is undefined outside a row or past the last column. */
static struct slot_st *row_of(uint64_t statement, uint32_t column)
{
    struct slot_st *s = st_of(statement);
    return s && column < (uint32_t)sqlite3_data_count(s->st) ? s : NULL;
}

uint32_t sx_column_type(uint64_t statement, uint32_t column)
{
    struct slot_st *s = row_of(statement, column);
    return s ? (uint32_t)sqlite3_column_type(s->st, (int)column) : 0;
}

int64_t sx_column_int(uint64_t statement, uint32_t column)
{
    struct slot_st *s = row_of(statement, column);
    return s ? sqlite3_column_int64(s->st, (int)column) : 0;
}

double sx_column_float(uint64_t statement, uint32_t column)
{
    struct slot_st *s = row_of(statement, column);
    return s ? sqlite3_column_double(s->st, (int)column) : 0;
}

uint64_t sx_column_bytes(uint64_t statement, uint32_t column, uint8_t *out, size_t cap)
{
    struct slot_st *s = row_of(statement, column);
    if (!s) return 0;
    const void *data = sqlite3_column_type(s->st, (int)column) == SQLITE_TEXT
        ? (const void *)sqlite3_column_text(s->st, (int)column)
        : sqlite3_column_blob(s->st, (int)column);
    size_t n = (size_t)sqlite3_column_bytes(s->st, (int)column);
    if (data && n && cap) memcpy(out, data, n < cap ? n : cap);
    return data ? n : 0;
}

int32_t sx_get_info(uint64_t db, sx_info *out)
{
    memset(out, 0, sizeof *out);
    struct slot_db *s = db_of(db);
    if (!s) return SX_MISUSE;
    out->code = s->last;
    out->os_errno = sqlite3_system_errno(s->db);
    out->changes = sqlite3_changes64(s->db);
    out->last_rowid = sqlite3_last_insert_rowid(s->db);
    out->in_transaction = !sqlite3_get_autocommit(s->db);
    int flag = -1;
    sqlite3_db_config(s->db, SQLITE_DBCONFIG_DEFENSIVE, -1, &flag);
    out->defensive = (uint8_t)flag;
    flag = -1;
    sqlite3_db_config(s->db, SQLITE_DBCONFIG_TRUSTED_SCHEMA, -1, &flag);
    out->trusted_schema = (uint8_t)flag;
    int64_t v = 0;
    int rc;
    if ((rc = pragma_int(s->db, "PRAGMA page_size", &v))) return rc;
    out->page_size = (uint32_t)v;
    if ((rc = pragma_int(s->db, "PRAGMA page_count", &v))) return rc;
    out->page_count = (uint32_t)v;
    if ((rc = pragma_int(s->db, "PRAGMA synchronous", &v))) return rc;
    out->durability = (uint8_t)v;
    if ((rc = pragma_int(s->db, "PRAGMA cell_size_check", &v))) return rc;
    out->cell_size_check = (uint8_t)v;
    if ((rc = pragma_int(s->db, "SELECT journal_mode='wal' FROM pragma_journal_mode", &v))) return rc;
    out->wal = (uint8_t)v;
    return SX_OK;
}

static size_t copy(const char *text, uint8_t *out, size_t cap)
{
    size_t n = strlen(text);
    if (n > cap) n = cap;
    if (n) memcpy(out, text, n);
    return n;
}

size_t sx_message(uint64_t db, uint8_t *out, size_t cap)
{
    struct slot_db *s = db_of(db);
    return s ? copy(sqlite3_errmsg(s->db), out, cap) : 0;
}

size_t sx_version(uint8_t *out, size_t cap)
{
    return copy(sqlite3_libversion(), out, cap);
}

static void direct(sqlite3_context *ctx, int argc, sqlite3_value **argv)
{
    (void)argc;
    (void)argv;
    sqlite3_result_int(ctx, 1);
}

int32_t sx_test_register(uint64_t db)
{
    struct slot_db *s = db_of(db);
    if (!s) return SX_MISUSE;
    /* No SQLITE_INNOCUOUS: with trusted_schema off, a schema must not be able to call it. */
    return sqlite3_create_function(s->db, "sx_test_direct", 0, SQLITE_UTF8, NULL, direct, NULL, NULL);
}

static uint64_t pattern(uint64_t seed, uint64_t field)
{
    uint64_t x = seed * 0x9E3779B97F4A7C15u + field * 0xBF58476D1CE4E5B9u;
    return x ^ (x >> 31);
}

#define INFO_FIELDS(F) F(code) F(os_errno) F(changes) F(last_rowid) F(page_size) F(page_count) \
    F(defensive) F(trusted_schema) F(wal) F(durability) F(cell_size_check) F(in_transaction) \
    F(reserved)
#define OPTION_FIELDS(F) F(busy_ms) F(create) F(wal) F(durability) F(reserved) F(max_value_bytes)

void sx_test_fill(sx_info *out, uint64_t seed)
{
    uint64_t field = 0;
#define S(f) out->f = (__typeof__(out->f))pattern(seed, field++);
    INFO_FIELDS(S)
#undef S
}

uint32_t sx_test_check(const sx_options *options, uint64_t seed)
{
    uint32_t field = 0;
#define C(f) if (options->f != (__typeof__(options->f))pattern(seed, field)) return field + 1; field++;
    OPTION_FIELDS(C)
#undef C
    return 0;
}
