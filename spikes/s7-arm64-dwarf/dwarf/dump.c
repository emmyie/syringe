/* The shim from C, so that the sanitizers can instrument it and libdwarf together.
 * Usage: dump dump PATH [DWP]   (same arguments as the Blood program) */
#include <stdio.h>
#include <string.h>
#include "shim.h"

int main(int argc, char **argv) {
    if (argc < 3 || strcmp(argv[1], "dump")) return 2;
    const char *dwp = argc > 3 ? argv[3] : "";
    s7_file *f = s7dw_open((const uint8_t *)argv[2], strlen(argv[2]), (const uint8_t *)dwp, strlen(dwp));
    if (!f) return 2;
    s7_rec r;
    for (uint64_t i = 0; i < s7dw_count(f) && s7dw_record(f, i, &r); i++) {
        uint8_t name[4096], file[4096];
        size_t n = s7dw_string(f, r.name, name, sizeof name), m = s7dw_string(f, r.file, file, sizeof file);
        printf("%u %u %u %u %llu %llu %llu %.*s\t%.*s\n", r.kind, r.tag, r.depth, r.flags, (unsigned long long)r.a,
               (unsigned long long)r.b, (unsigned long long)r.c, (int)n, (char *)name, (int)m, (char *)file);
    }
    s7dw_close(f);
    return 0;
}
