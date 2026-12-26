/* What is to be told of each parameter, when compiled with -O2 by GCC and by Clang. A line "//! function register
   read TOUCH write TOUCH [counts yes|no]" says the whole entry, "//! function register unknown" that nothing may be
   told, and "//# function register yes", "no" or "unknown" only whether the address is used as a number. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define N __attribute__((noinline))
long sink;
char *kept;
void (*volatile hook)(char *);

//! text_length rdi read text write none counts no
N long text_length(const char *s) { return strlen(s) + 1; }
//! compared rdi read text write none counts no
N int compared(const char *a) { return strcmp(a, "value") == 0; }
//! printed rdi read text write none counts no
N void printed(const char *name, int x) { printf("%s is %d\n", name, x); sink++; }
//! precise rdi read text write none counts no
//! precise rsi read times rdx 32 sign 1 0 write none counts no
N void precise(const char *name, const char *buf, int n) { fprintf(stderr, "%s: %.*s|\n", name, n, buf); sink++; }

//! cleared rdi read none write 16 counts no
N void cleared(long *p) { p[0] = 0; p[1] = 0; }
//! third rdi read 12 write none counts no
N long third(const int *p) { return p[2] + 1; }
//! in_front rdi read none before write none counts no
N long in_front(const char *p) { return p[-1] + 1; }
//! by_byte rdi read 1024 write none counts no
N long by_byte(const int *p, long i) { return p[(unsigned char)i] + 1; }
//! by_mask rdi read none write 16 counts no
N void by_mask(char *p, long i) { p[i & 15] = 1; sink++; }
//! if_given rdi read text write none counts no
N long if_given(const char *p) { if (p) sink += strlen(p); return sink; }
//! never_used rdi read none write none counts no
N long never_used(const char *p, long x) { return x + 1; }
//! only_compared rdi read 1 write none counts yes
//! only_compared rsi read none write none counts yes
N long only_compared(const char *p, const char *end) { return p < end ? *p : 7; }

//! stored rdi unknown
N void stored(char *p) { kept = p; }
//! given_back rdi unknown
N char *given_back(char *p) { sink++; return p; }
//! through_pointer rdi unknown
N void through_pointer(char *p) { hook(p); sink++; }
//! measured_from rdi unknown
N long measured_from(const char *p) { return p - kept; }

//! shifted rdi read none write 32 counts no
N void shifted(long *p) { cleared(p + 2); sink++; }
//! added rdi read 16 write none counts no
N long added(const int *p) { return third(p + 1) + 1; }
//! itself rdi read none write 8 counts no
N void itself(long *p, int n) { if (n > 0) { p[0] = n; itself(p, n - 1); } sink++; }
//! grows rdi read none write any counts no
N void grows(char *p, int n) { if (n > 0) { *p = 0; grows(p + 8, n - 1); } sink++; }
//! counted_by rdi read none write times rsi 64 zero 1 0 counts no
N int counted_by(char *p, size_t n) { memset(p, 0, n); sink++; return 0; }
//! fixed_count rdi read none write 24 counts no
N int fixed_count(char *p) { counted_by(p, 24); sink++; return 0; }
//! passed_count rdi read none write times rsi 64 zero 1 8 counts no
N int passed_count(char *p, size_t n) { counted_by(p + 8, n); sink++; return 0; }
//! int_count rdi read none write times rsi 32 sign 4 0 counts no
N int int_count(int *p, int n) { memset(p, 0, n * sizeof *p); sink++; return 0; }
//! copied rdi read none write times rdx 64 zero 1 0 counts no
//! copied rsi read times rdx 64 zero 1 0 write none counts no
N int copied(char *to, const char *from, size_t n) { memcpy(to, from, n); sink++; return 0; }
//! through_local rdi read text write none counts no
N long through_local(const char *s) { char b[64]; snprintf(b, sizeof b, "%s/x", s); return strlen(b); }
//! written_out rdi read times rsi 64 zero 1 0 write none counts no
N void written_out(const char *p, size_t n) { sink += write(1, p, n); }
//! whole rdi read 32 write none counts no
N long whole(const long *p) { long t[4]; memcpy(t, p, sizeof t); return t[sink & 3]; }

struct holder { char *p; long n; };
char apart[16];
//! copied_apart rdi unknown
N void copied_apart(char *p, long n) {
    struct holder h = {p, n}; const char *from = (const char *)&h; volatile char *to = apart;
    for (long k = 0; k < n; k++) to[k & 15] = from[k & 15];
}
//! changed_apart rdi read any before write none
N long changed_apart(char *p, long i) {
    volatile struct holder h = {p, 0}; ((volatile char *)&h)[i & 7] = 0; return *h.p;
}
//! low_byte rdi unknown
N void low_byte(char *p) { apart[0] = (char)(long)p; sink++; }
//! aligned rdi read none write none counts yes
N long aligned(const char *p, const char *q) { return p != q && ((long)p & 7) == 0; }

/* Whether the address is used as a number. */
//# walked rdi no
//# walked rsi yes
N long walked(const long *p, long n) { long s = 0; for (const long *q = p; q != p + n; q++) s += *q; return s; }
//# between rdi yes
//# between rsi yes
N long between(const long *p, const long *end) { long s = 0; while (p < end) s += *p++; return s; }
//! or_nothing rdi read 8 write none counts no
N long or_nothing(const long *p) { return p ? *p : 0; }
//! same rdi read none write none counts yes
//! same rsi read none write none counts yes
N long same(const char *p, const char *q) { return p == q; }
long weights[256];
//! hashed rdi read any before write none counts yes
N long hashed(const char *p) { return weights[((unsigned long)p * 0x9E3779B97F4A7C15ul) >> 56]; }
//! apart_by rdi read none write none counts yes
//! apart_by rsi read none write none counts yes
N long apart_by(const char *p, const char *q) { return q - p > 3; }
//! handed_to_same rdi read none write none counts yes
N long handed_to_same(const char *p) { return same(p, apart) + 1; }
//# handed_to_walk rdi no
N long handed_to_walk(const long *p) { return walked(p, 4) + 1; }
//! length_of rdi read none write none counts yes
N long length_of(long n, char *to) { memset(to, 0, n); return 1; }

/* A table that is nowhere read is still told from another by where it is. */
static const int none[4];
//! is_none rdi read none write none counts yes
N long is_none(const int *p) { return p == none; }
//! is_none_too rdi read none write none counts yes
N long is_none_too(const int *p) { return is_none(p) + 1; }
char room[64];
//! before_end rdi read none write none counts yes
N long before_end(const char *p, long n) { return p < room + n; }
//! behind_itself rdi read none write none counts no
N long behind_itself(const char *p, long n) { return p + n > p + 3; }
/* What the library gives back is the address again. */
//! copy_given rdi unknown
//! copy_given rsi read 4 write none counts no
N void *copy_given(char *to, const char *from) { sink++; return memcpy(to, from, 4); }
//! copy_compared rdi read none write 24 counts yes
//! copy_compared rsi read 24 write none counts no
N long copy_compared(char *to, const char *from) { return memcpy(to, from, 24) == (void *)apart; }
//! found rdi read text write none counts no
N long found(const char *s) { return strchr(s, 'x') != 0; }
//! found_after rdi read text write none counts no
N long found_after(const char *s) { const char *at = strchr(s, 'x'); return at ? at - s : -1; }
//! found_there rdi read text write none counts yes
//! found_there rsi read none write none counts yes
N long found_there(const char *s, const char *t) { return strchr(s, 'x') == t; }

int main(int argc, char **argv) {
    char buf[128]; long l[8]; int i[64] = {0};
    sink += text_length(argv[0]) + compared(argv[0]) + third(i) + in_front(argv[0] + 1) + by_byte(i, argc);
    printed("x", argc); precise("y", buf, argc); cleared(l); by_mask(buf, argc); sink += if_given(argv[0]);
    sink += never_used(buf, 1) + only_compared(buf, buf + 3); stored(buf); sink += *given_back(buf);
    through_pointer(buf); sink += measured_from(buf); shifted(l); sink += added(i); itself(l, argc); grows(buf, argc);
    counted_by(buf, 8); fixed_count(buf); passed_count(buf, 8); int_count(i, argc); copied(buf, argv[0], argc);
    sink += through_local(argv[0]); written_out(buf, 3); sink += whole(l);
    sink += walked(l, argc) + between(l, l + argc) + or_nothing(l) + same(buf, argv[0]) + hashed(buf);
    sink += apart_by(buf, argv[0]) + handed_to_same(buf) + handed_to_walk(l) + length_of(argc, buf);
    sink += is_none(i) + is_none_too(i) + before_end(buf, argc) + behind_itself(buf, argc);
    sink += (long)copy_given(buf, apart) + copy_compared(buf, apart) + found(buf) + found_after(buf) + found_there(buf, apart);
    copied_apart(buf, argc); sink += changed_apart(buf, argc); low_byte(buf); sink += aligned(buf, buf + argc);
    return sink;
}
