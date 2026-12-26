/* What is to be told of each parameter, when compiled with -O2 by GCC and by Clang. A line "//! function register
   read TOUCH write TOUCH" says the whole entry, "//! function register unknown" that nothing may be told. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define N __attribute__((noinline))
long sink;
char *kept;
void (*volatile hook)(char *);

//! text_length rdi read text write none
N long text_length(const char *s) { return strlen(s) + 1; }
//! compared rdi read text write none
N int compared(const char *a) { return strcmp(a, "value") == 0; }
//! printed rdi read text write none
N void printed(const char *name, int x) { printf("%s is %d\n", name, x); sink++; }
//! precise rdi read text write none
//! precise rsi read times rdx 32 sign 1 0 write none
N void precise(const char *name, const char *buf, int n) { fprintf(stderr, "%s: %.*s|\n", name, n, buf); sink++; }

//! cleared rdi read none write 16
N void cleared(long *p) { p[0] = 0; p[1] = 0; }
//! third rdi read 12 write none
N long third(const int *p) { return p[2] + 1; }
//! in_front rdi read none before write none
N long in_front(const char *p) { return p[-1] + 1; }
//! by_byte rdi read 1024 write none
N long by_byte(const int *p, long i) { return p[(unsigned char)i] + 1; }
//! by_mask rdi read none write 16
N void by_mask(char *p, long i) { p[i & 15] = 1; sink++; }
//! if_given rdi read text write none
N long if_given(const char *p) { if (p) sink += strlen(p); return sink; }
//! never_used rdi read none write none
N long never_used(const char *p, long x) { return x + 1; }
//! only_compared rdi read 1 write none
//! only_compared rsi read none write none
N long only_compared(const char *p, const char *end) { return p < end ? *p : 7; }

//! stored rdi unknown
N void stored(char *p) { kept = p; }
//! given_back rdi unknown
N char *given_back(char *p) { sink++; return p; }
//! through_pointer rdi unknown
N void through_pointer(char *p) { hook(p); sink++; }
//! measured_from rdi unknown
N long measured_from(const char *p) { return p - kept; }

//! shifted rdi read none write 32
N void shifted(long *p) { cleared(p + 2); sink++; }
//! added rdi read 16 write none
N long added(const int *p) { return third(p + 1) + 1; }
//! itself rdi read none write 8
N void itself(long *p, int n) { if (n > 0) { p[0] = n; itself(p, n - 1); } sink++; }
//! grows rdi read none write any
N void grows(char *p, int n) { if (n > 0) { *p = 0; grows(p + 8, n - 1); } sink++; }
//! counted_by rdi read none write times rsi 64 zero 1 0
N int counted_by(char *p, size_t n) { memset(p, 0, n); sink++; return 0; }
//! fixed_count rdi read none write 24
N int fixed_count(char *p) { counted_by(p, 24); sink++; return 0; }
//! passed_count rdi read none write times rsi 64 zero 1 8
N int passed_count(char *p, size_t n) { counted_by(p + 8, n); sink++; return 0; }
//! int_count rdi read none write times rsi 32 sign 4 0
N int int_count(int *p, int n) { memset(p, 0, n * sizeof *p); sink++; return 0; }
//! copied rdi read none write times rdx 64 zero 1 0
//! copied rsi read times rdx 64 zero 1 0 write none
N int copied(char *to, const char *from, size_t n) { memcpy(to, from, n); sink++; return 0; }
//! through_local rdi read text write none
N long through_local(const char *s) { char b[64]; snprintf(b, sizeof b, "%s/x", s); return strlen(b); }
//! written_out rdi read times rsi 64 zero 1 0 write none
N void written_out(const char *p, size_t n) { sink += write(1, p, n); }
//! whole rdi read 32 write none
N long whole(const long *p) { long t[4]; memcpy(t, p, sizeof t); return t[sink & 3]; }

int main(int argc, char **argv) {
    char buf[128]; long l[8]; int i[64] = {0};
    sink += text_length(argv[0]) + compared(argv[0]) + third(i) + in_front(argv[0] + 1) + by_byte(i, argc);
    printed("x", argc); precise("y", buf, argc); cleared(l); by_mask(buf, argc); sink += if_given(argv[0]);
    sink += never_used(buf, 1) + only_compared(buf, buf + 3); stored(buf); sink += *given_back(buf);
    through_pointer(buf); sink += measured_from(buf); shifted(l); sink += added(i); itself(l, argc); grows(buf, argc);
    counted_by(buf, 8); fixed_count(buf); passed_count(buf, 8); int_count(i, argc); copied(buf, argv[0], argc);
    sink += through_local(argv[0]); written_out(buf, 3); sink += whole(l);
    return sink;
}
