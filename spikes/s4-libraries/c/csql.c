/* The plain C program the Blood writer is compared with: SQLite's own interface, the
 * same settings, the same transaction. usage: csql DATABASE TRANSACTIONS */
#define _POSIX_C_SOURCE 200809L
#include "sqlite3.h"
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

#define ROWS 10
#define BLOB 200
#define OK(x) do { if ((x) != SQLITE_OK) goto failed; } while (0)
#define DONE(x) do { if ((x) != SQLITE_DONE) goto failed; } while (0)

static uint64_t now(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000000u + (uint64_t)t.tv_nsec;
}

int main(int argc, char **argv)
{
    if (argc != 3) return 2;
    sqlite3 *db = NULL;
    sqlite3_stmt *insert = NULL, *count = NULL;
    long turns = atol(argv[2]);
    unsigned char blob[BLOB] = {0};
    OK(sqlite3_open(argv[1], &db));
    OK(sqlite3_db_config(db, SQLITE_DBCONFIG_DEFENSIVE, 1, NULL));
    OK(sqlite3_db_config(db, SQLITE_DBCONFIG_TRUSTED_SCHEMA, 0, NULL));
    OK(sqlite3_exec(db, "PRAGMA cell_size_check=ON; PRAGMA mmap_size=0; PRAGMA journal_mode=WAL;"
                        "PRAGMA synchronous=2; CREATE TABLE t(seq INTEGER PRIMARY KEY, b BLOB);"
                        "CREATE TABLE c(turns INTEGER); INSERT INTO c VALUES(0)", 0, 0, 0));
    OK(sqlite3_prepare_v2(db, "INSERT INTO t VALUES(?1, ?2)", -1, &insert, NULL));
    OK(sqlite3_prepare_v2(db, "UPDATE c SET turns=?1", -1, &count, NULL));
    uint64_t start = now();
    for (long turn = 0; turn < turns; turn++) {
        OK(sqlite3_exec(db, "BEGIN IMMEDIATE", 0, 0, 0));
        for (int r = 0; r < ROWS; r++) {
            sqlite3_bind_int64(insert, 1, turn * ROWS + r);
            sqlite3_bind_blob(insert, 2, blob, BLOB, SQLITE_TRANSIENT);
            DONE(sqlite3_step(insert));
            sqlite3_reset(insert);
        }
        sqlite3_bind_int64(count, 1, turn + 1);
        DONE(sqlite3_step(count));
        sqlite3_reset(count);
        OK(sqlite3_exec(db, "COMMIT", 0, 0, 0));
    }
    uint64_t ns = now() - start;
    printf("bench: transactions=%ld rows_each=%d blob_bytes=%d ns=%" PRIu64 " per_second=%" PRIu64 "\n",
           turns, ROWS, BLOB, ns, (uint64_t)turns * 1000000000u / (ns ? ns : 1));
    sqlite3_finalize(insert);
    sqlite3_finalize(count);
    return sqlite3_close(db) != SQLITE_OK;
failed:
    fprintf(stderr, "csql: %s\n", sqlite3_errmsg(db));
    return 1;
}
