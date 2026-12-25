/* Everything that may wait for a disk, on threads of its own. A thread serves
 * requests from one end of a socket pair, one after another; the host's loop holds
 * the other end and never waits. Both ends are in this program (db.blood is the
 * other side).
 *
 * Request:  u32 length of the rest, u8 operation, payload.
 * Reply:    u32 length of the rest, u8 operation, i32 result (0, or an error),
 *           payload; after an error the payload says why, in words.
 * Numbers are little-endian. A text or blob is u32 length and the bytes. A value
 * is u8 type (0 null, 1 integer: 8 bytes, 2 text, 3 blob) and its content. A
 * statement is its SQL as a text, u16 count of parameters and the values.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <libgen.h>
#include <limits.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/types.h>
#include <unistd.h>

#include "sqlite3.h"

/* "SyR1": marks a project file as ours. */
#define APP_ID 0x53795231u
#define MOST_REQUEST (512u << 20)
#define MOST_PROGRAM (1u << 30)
#define MOST_REPLY (1u << 30)

enum { OP_PROBE = 1, OP_CREATE, OP_OPEN, OP_RUN, OP_QUERY, OP_HASH, OP_STAT, OP_REMOVE, OP_CLOSE };
enum { F_READONLY = 1, F_RELAXED = 2, F_CREATE = 4 };

struct out { uint8_t *p; size_t n, cap; int broken; };
struct in { const uint8_t *p; size_t n, at; int broken; };
struct server { int fd; sqlite3 *db; char error[512]; };

static void put(struct out *o, const void *p, size_t n) {
    if (o->broken || n > MOST_REPLY || o->n + n > MOST_REPLY) { o->broken = 1; return; }
    if (o->n + n > o->cap) {
        size_t cap = o->cap ? o->cap : 4096;
        while (cap < o->n + n) cap *= 2;
        uint8_t *q = realloc(o->p, cap);
        if (!q) { o->broken = 1; return; }
        o->p = q;
        o->cap = cap;
    }
    if (n) memcpy(o->p + o->n, p, n);
    o->n += n;
}
static void put8(struct out *o, uint8_t v) { put(o, &v, 1); }
static void put16(struct out *o, uint16_t v) { uint8_t b[2] = {(uint8_t)v, (uint8_t)(v >> 8)}; put(o, b, 2); }
static void put32(struct out *o, uint32_t v) {
    uint8_t b[4];
    for (int i = 0; i < 4; i++) b[i] = (uint8_t)(v >> (8 * i));
    put(o, b, 4);
}
static void put64(struct out *o, uint64_t v) { put32(o, (uint32_t)v); put32(o, (uint32_t)(v >> 32)); }

static const uint8_t *take(struct in *i, size_t n) {
    if (i->broken || n > i->n - i->at) { i->broken = 1; return NULL; }
    const uint8_t *p = i->p + i->at;
    i->at += n;
    return p;
}
static uint32_t get(struct in *i, int bytes) {
    const uint8_t *p = take(i, (size_t)bytes);
    uint32_t v = 0;
    if (p) for (int k = 0; k < bytes; k++) v |= (uint32_t)p[k] << (8 * k);
    return v;
}
static uint64_t get64(struct in *i) {
    uint64_t lo = get(i, 4);
    return lo | (uint64_t)get(i, 4) << 32;
}
static int get_path(struct in *i, char *out, size_t cap) {
    uint32_t n = get(i, 4);
    const uint8_t *p = take(i, n);
    if (!p || n == 0 || n >= cap || memchr(p, 0, n)) return -1;
    memcpy(out, p, n);
    out[n] = 0;
    return 0;
}

static int fail(struct server *s, int code, const char *why) {
    snprintf(s->error, sizeof s->error, "%s", why);
    return code ? code : -1;
}
static int fail_db(struct server *s, int code) {
    return fail(s, code, s->db ? sqlite3_errmsg(s->db) : sqlite3_errstr(code));
}
static int fail_os(struct server *s) { int e = errno; return fail(s, e, strerror(e)); }

/* ---- SQLite ---- */

static int bind_all(sqlite3_stmt *st, struct in *i, uint32_t count) {
    for (uint32_t k = 1; k <= count; k++) {
        uint8_t type = (uint8_t)get(i, 1);
        int rc = SQLITE_OK;
        if (type == 1) {
            rc = sqlite3_bind_int64(st, (int)k, (sqlite3_int64)get64(i));
        } else if (type == 2 || type == 3) {
            uint32_t n = get(i, 4);
            const uint8_t *p = take(i, n);
            if (!p) return SQLITE_MISUSE;
            /* A null pointer would bind NULL, not an empty value. */
            if (type == 2) rc = sqlite3_bind_text64(st, (int)k, n ? (const char *)p : "", n, SQLITE_TRANSIENT, SQLITE_UTF8);
            else rc = n ? sqlite3_bind_blob64(st, (int)k, p, n, SQLITE_TRANSIENT) : sqlite3_bind_zeroblob(st, (int)k, 0);
        } else if (type != 0) {
            return SQLITE_MISUSE;
        }
        if (rc != SQLITE_OK || i->broken) return rc ? rc : SQLITE_MISUSE;
    }
    return SQLITE_OK;
}

static void put_row(struct out *o, sqlite3_stmt *st) {
    int columns = sqlite3_column_count(st);
    for (int c = 0; c < columns; c++) {
        int type = sqlite3_column_type(st, c);
        if (type == SQLITE_INTEGER) {
            put8(o, 1);
            put64(o, (uint64_t)sqlite3_column_int64(st, c));
        } else if (type == SQLITE_TEXT || type == SQLITE_BLOB) {
            const void *p = type == SQLITE_TEXT ? (const void *)sqlite3_column_text(st, c) : sqlite3_column_blob(st, c);
            int n = sqlite3_column_bytes(st, c);
            put8(o, type == SQLITE_TEXT ? 2 : 3);
            put32(o, p ? (uint32_t)n : 0);
            if (p) put(o, p, (size_t)n);
        } else {
            put8(o, 0);
        }
    }
}

/* One statement of the request. With rows, they are counted and appended. */
static int statement(struct server *s, struct in *i, struct out *rows, uint32_t *count) {
    uint32_t n = get(i, 4);
    const uint8_t *sql = take(i, n);
    uint32_t params = get(i, 2);
    if (!sql || i->broken) return fail(s, SQLITE_MISUSE, "a request that does not decode");
    sqlite3_stmt *st = NULL;
    int rc = sqlite3_prepare_v2(s->db, (const char *)sql, (int)n, &st, NULL);
    if (rc == SQLITE_OK) rc = bind_all(st, i, params);
    if (rc == SQLITE_OK) {
        while ((rc = sqlite3_step(st)) == SQLITE_ROW) {
            if (rows) {
                if (*count == 0) put16(rows, (uint16_t)sqlite3_column_count(st));
                put_row(rows, st);
                (*count)++;
            }
        }
        rc = rc == SQLITE_DONE ? SQLITE_OK : rc;
    }
    if (rc != SQLITE_OK) fail_db(s, rc);
    sqlite3_finalize(st);
    return rc;
}

/* Every statement of the request in one transaction: all or none. */
static int run(struct server *s, struct in *i) {
    if (!s->db) return fail(s, SQLITE_MISUSE, "no database is open");
    int rc = sqlite3_exec(s->db, "BEGIN IMMEDIATE", 0, 0, 0);
    if (rc != SQLITE_OK) return fail_db(s, rc);
    while (rc == SQLITE_OK && i->at < i->n) rc = statement(s, i, NULL, NULL);
    if (rc == SQLITE_OK) {
        rc = sqlite3_exec(s->db, "COMMIT", 0, 0, 0);
        if (rc != SQLITE_OK) fail_db(s, rc);
    }
    if (rc != SQLITE_OK) sqlite3_exec(s->db, "ROLLBACK", 0, 0, 0);
    return rc;
}

static int query(struct server *s, struct in *i, struct out *o) {
    if (!s->db) return fail(s, SQLITE_MISUSE, "no database is open");
    size_t at = o->n;
    uint32_t count = 0;
    put32(o, 0);
    int rc = statement(s, i, o, &count);
    if (o->broken) return fail(s, SQLITE_TOOBIG, "the answer is too large");
    for (int k = 0; k < 4; k++) o->p[at + k] = (uint8_t)(count >> (8 * k));
    return rc;
}

static int configure(sqlite3 *db, uint8_t flags) {
    int rc = sqlite3_db_config(db, SQLITE_DBCONFIG_DEFENSIVE, 1, NULL);
    if (rc == SQLITE_OK) rc = sqlite3_db_config(db, SQLITE_DBCONFIG_TRUSTED_SCHEMA, 0, NULL);
    /* One host has the file to itself, for as long as it has it open. */
    if (rc == SQLITE_OK)
        rc = sqlite3_exec(db, "PRAGMA locking_mode=EXCLUSIVE; PRAGMA cell_size_check=ON; PRAGMA mmap_size=0;", 0, 0, 0);
    if (rc == SQLITE_OK && !(flags & F_READONLY)) {
        rc = sqlite3_exec(db, "PRAGMA journal_mode=WAL;", 0, 0, 0);
        if (rc == SQLITE_OK)
            rc = sqlite3_exec(db, flags & F_RELAXED ? "PRAGMA synchronous=OFF" : "PRAGMA synchronous=FULL", 0, 0, 0);
        if (rc == SQLITE_OK) rc = sqlite3_exec(db, "BEGIN EXCLUSIVE; COMMIT;", 0, 0, 0);
    }
    if (rc == SQLITE_OK) rc = sqlite3_exec(db, "SELECT count(*) FROM sqlite_schema", 0, 0, 0);
    return rc;
}

static int no_log(const char *path) {
    char beside[PATH_MAX + 8];
    struct stat st;
    snprintf(beside, sizeof beside, "%s-wal", path);
    return stat(beside, &st) ? errno == ENOENT : st.st_size == 0;
}

/* file:PATH?immutable=1, with what would mean something in a URI escaped. out
 * has room for three bytes for each of the path and 32 more. */
static void as_uri(const char *path, char *out) {
    out += sprintf(out, "file:");
    for (const unsigned char *p = (const unsigned char *)path; *p; p++)
        if (*p == '%' || *p == '?' || *p == '#') out += sprintf(out, "%%%02X", *p);
        else *out++ = (char)*p;
    strcpy(out, "?immutable=1");
}

static int open_db(struct server *s, struct in *i) {
    char path[PATH_MAX];
    uint8_t flags = (uint8_t)get(i, 1);
    if (get_path(i, path, sizeof path)) return fail(s, SQLITE_MISUSE, "a path that cannot be used");
    if (s->db) sqlite3_close(s->db), s->db = NULL;
    int how = SQLITE_OPEN_NOFOLLOW | SQLITE_OPEN_EXRESCODE
            | (flags & F_READONLY ? SQLITE_OPEN_READONLY : SQLITE_OPEN_READWRITE)
            | (flags & F_CREATE ? SQLITE_OPEN_CREATE : 0);
    sqlite3 *db = NULL;
    char uri[3 * PATH_MAX + 32];
    const char *name = path;
    /* A database that may not be written and has nothing left to take over from
     * its log is read as it lies: WAL would want to make files beside it. */
    if ((flags & F_READONLY) && no_log(path)) {
        as_uri(path, uri);
        name = uri;
        how |= SQLITE_OPEN_URI;
    }
    int rc = sqlite3_open_v2(name, &db, how, NULL);
    /* A file that may not be written is opened read-only without a word. */
    if (rc == SQLITE_OK && !(flags & F_READONLY) && sqlite3_db_readonly(db, "main") == 1) {
        sqlite3_close(db);
        return fail(s, SQLITE_READONLY, "it cannot be written");
    }
    if (rc == SQLITE_OK) rc = configure(db, flags);
    if (rc != SQLITE_OK) {
        fail(s, rc, db ? sqlite3_errmsg(db) : sqlite3_errstr(rc));
        sqlite3_close(db);
        return rc;
    }
    s->db = db;
    return SQLITE_OK;
}

/* ---- files ---- */

/* What is at a path: 0 nothing, 1 a project of ours, 2 something else, 3 cannot
 * tell. Then the layout version, and whether the folder can be written. */
static int probe(struct server *s, struct in *i, struct out *o) {
    char path[PATH_MAX];
    if (get_path(i, path, sizeof path)) return fail(s, EINVAL, "a path that cannot be used");
    uint8_t state = 0;
    uint32_t version = 0;
    struct stat st;
    if (lstat(path, &st) == 0) {
        state = 2;
        if (S_ISREG(st.st_mode) && st.st_size >= 100) {
            uint8_t head[100];
            int fd = open(path, O_RDONLY | O_CLOEXEC | O_NOFOLLOW);
            if (fd < 0 || pread(fd, head, 100, 0) != 100) {
                state = 3;
            } else if (!memcmp(head, "SQLite format 3", 16)) {
                uint32_t app = (uint32_t)head[68] << 24 | head[69] << 16 | head[70] << 8 | head[71];
                version = (uint32_t)head[60] << 24 | head[61] << 16 | head[62] << 8 | head[63];
                if (app == APP_ID) state = 1;
            }
            if (fd >= 0) close(fd);
        }
    } else if (errno != ENOENT && errno != ENOTDIR && errno != ENAMETOOLONG) {
        state = 3;
    }
    char folder[PATH_MAX];
    snprintf(folder, sizeof folder, "%s", path);
    put8(o, state);
    put32(o, version);
    put8(o, access(dirname(folder), W_OK | X_OK) == 0);
    return 0;
}

/* Make a new database from the statements of the request and put it at the path,
 * whole or not at all, and never over anything that is there. */
static int create(struct server *s, struct in *i) {
    char path[PATH_MAX], temporary[PATH_MAX + 32];
    if (get_path(i, path, sizeof path)) return fail(s, EINVAL, "a path that cannot be used");
    snprintf(temporary, sizeof temporary, "%s.new-XXXXXX", path);
    int fd = mkostemp(temporary, O_CLOEXEC);
    if (fd < 0) return fail_os(s);
    close(fd);
    if (s->db) sqlite3_close(s->db), s->db = NULL;
    int rc = sqlite3_open_v2(temporary, &s->db, SQLITE_OPEN_READWRITE | SQLITE_OPEN_EXRESCODE, NULL);
    if (rc == SQLITE_OK) {
        char pragma[96];
        snprintf(pragma, sizeof pragma, "PRAGMA synchronous=FULL; PRAGMA application_id=%u;", APP_ID);
        rc = sqlite3_exec(s->db, pragma, 0, 0, 0);
    }
    if (rc != SQLITE_OK) fail_db(s, rc);
    if (rc == SQLITE_OK) rc = run(s, i);
    sqlite3_close(s->db);
    s->db = NULL;
    if (rc == SQLITE_OK && link(temporary, path)) rc = fail_os(s);
    unlink(temporary);
    if (rc == SQLITE_OK) {
        char folder[PATH_MAX];
        snprintf(folder, sizeof folder, "%s", path);
        int d = open(dirname(folder), O_RDONLY | O_DIRECTORY | O_CLOEXEC);
        if (d >= 0) {
            if (fsync(d)) rc = fail_os(s);
            close(d);
        }
    }
    return rc;
}

/* Delete a database of ours that is damaged, with what SQLite puts beside it. */
static int remove_db(struct server *s, struct in *i) {
    char path[PATH_MAX], beside[PATH_MAX + 16];
    if (get_path(i, path, sizeof path)) return fail(s, EINVAL, "a path that cannot be used");
    if (s->db) sqlite3_close(s->db), s->db = NULL;
    const char *ends[] = {"", "-wal", "-shm", "-journal"};
    for (int k = 0; k < 4; k++) {
        snprintf(beside, sizeof beside, "%s%s", path, ends[k]);
        if (unlink(beside) && errno != ENOENT) return fail_os(s);
    }
    return 0;
}

static void stamp(struct out *o, const struct stat *st) {
    put64(o, (uint64_t)st->st_size);
    put64(o, (uint64_t)st->st_mtim.tv_sec * 1000000000u + (uint64_t)st->st_mtim.tv_nsec);
}

static int stat_file(struct server *s, struct in *i, struct out *o) {
    char path[PATH_MAX];
    struct stat st;
    if (get_path(i, path, sizeof path)) return fail(s, EINVAL, "a path that cannot be used");
    if (stat(path, &st)) return fail_os(s);
    stamp(o, &st);
    return 0;
}

/* sha256.c: copy at most most bytes from one descriptor to the other and hash
 * them. 0, or -1 if it cannot be done. */
int hx_copy_hashed(int from, int to, uint64_t most, uint8_t digest[32]);

/* Copy a program into memory that workers can read, and hash what was copied: all
 * of them then see the same bytes, whatever happens to the file. The reply is the
 * descriptor, the size and time of the file, and the SHA-256. */
static int hash_file(struct server *s, struct in *i, struct out *o) {
    char path[PATH_MAX];
    struct stat st;
    uint8_t digest[32];
    if (get_path(i, path, sizeof path)) return fail(s, EINVAL, "a path that cannot be used");
    int from = open(path, O_RDONLY | O_CLOEXEC | O_NONBLOCK);
    if (from < 0) return fail_os(s);
    if (fstat(from, &st) || !S_ISREG(st.st_mode) || st.st_size > (off_t)MOST_PROGRAM) {
        close(from);
        return fail(s, EINVAL, "not a file of at most 1 GiB");
    }
    int to = memfd_create("syringe-program", MFD_CLOEXEC | MFD_ALLOW_SEALING);
    int bad = to < 0 || hx_copy_hashed(from, to, MOST_PROGRAM, digest);
    close(from);
    if (bad) {
        if (to >= 0) close(to);
        return fail(s, EIO, "the file cannot be read or copied");
    }
    fcntl(to, F_ADD_SEALS, F_SEAL_WRITE | F_SEAL_GROW | F_SEAL_SHRINK | F_SEAL_SEAL);
    put32(o, (uint32_t)to);
    stamp(o, &st);
    put(o, digest, 32);
    return 0;
}

/* ---- the thread ---- */

static int all(int fd, void *p, size_t n, int writing) {
    uint8_t *at = p;
    while (n) {
        ssize_t r = writing ? send(fd, at, n, MSG_NOSIGNAL) : read(fd, at, n);
        if (r < 0 && errno == EINTR) continue;
        if (r <= 0) return -1;
        at += r;
        n -= (size_t)r;
    }
    return 0;
}

static int serve(struct server *s, uint8_t op, struct in *i, struct out *o) {
    switch (op) {
    case OP_PROBE: return probe(s, i, o);
    case OP_CREATE: return create(s, i);
    case OP_OPEN: return open_db(s, i);
    case OP_RUN: return run(s, i);
    case OP_QUERY: return query(s, i, o);
    case OP_HASH: return hash_file(s, i, o);
    case OP_STAT: return stat_file(s, i, o);
    case OP_REMOVE: return remove_db(s, i);
    case OP_CLOSE:
        /* Closing writes the log into the file and removes it. */
        sqlite3_close(s->db);
        s->db = NULL;
        return 0;
    default: return fail(s, EINVAL, "no such operation");
    }
}

static int answer(struct server *s, const uint8_t *request, uint32_t n) {
    struct in i = {request + 1, n - 1, 0, 0};
    struct out body = {0}, o = {0};
    s->error[0] = 0;
    int rc = serve(s, request[0], &i, &body);
    put32(&o, 0);
    put8(&o, request[0]);
    put32(&o, (uint32_t)rc);
    if (rc == 0) put(&o, body.p, body.n);
    else put(&o, s->error, strlen(s->error));
    free(body.p);
    int gone = -1;
    if (!o.broken) {
        uint32_t length = (uint32_t)(o.n - 4);
        for (int k = 0; k < 4; k++) o.p[k] = (uint8_t)(length >> (8 * k));
        gone = all(s->fd, o.p, o.n, 1);
    }
    free(o.p);
    return gone;
}

static void *server(void *arg) {
    struct server *s = arg;
    for (;;) {
        uint8_t head[4];
        if (all(s->fd, head, 4, 0)) break;
        uint32_t n = head[0] | head[1] << 8 | head[2] << 16 | (uint32_t)head[3] << 24;
        if (n == 0 || n > MOST_REQUEST) break;
        uint8_t *request = malloc(n);
        int gone = !request || all(s->fd, request, n, 0) || answer(s, request, n);
        free(request);
        if (gone) break;
    }
    if (s->db) sqlite3_close(s->db);
    close(s->fd);
    free(s);
    return NULL;
}

/* Start a thread; returns the descriptor the host talks to it through, or -1. */
int32_t hx_disk_start(void) {
    int v[2];
    if (socketpair(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0, v)) return -1;
    struct server *s = calloc(1, sizeof *s);
    pthread_t t;
    if (!s || fcntl(v[0], F_SETFL, O_NONBLOCK)) goto failed;
    s->fd = v[1];
    if (pthread_create(&t, NULL, server, s)) goto failed;
    pthread_detach(t);
    return v[0];
failed:
    free(s);
    close(v[0]);
    close(v[1]);
    return -1;
}
