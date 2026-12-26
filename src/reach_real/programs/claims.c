/* What is to be told of each parameter, when compiled with -O2 by GCC and by Clang. A line "//! function register
   read TOUCH write TOUCH [counts yes|no]" says the whole entry, "//! function register unknown" that nothing may be
   told, and "//# function register yes", "no" or "unknown" only whether the address is used as a number. */
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#define N __attribute__((noinline))
/* Without the canary: its call on failure looks as if it were handed what lies at the bottom of the frame, which
   would hide what is to be seen here. */
#define BARE __attribute__((noinline, no_stack_protector))
/* For a shape that the compiler would otherwise straighten out. */
#ifdef __clang__
#define AS_WRITTEN __attribute__((noinline, optnone))
#else
#define AS_WRITTEN __attribute__((noinline, optimize("O0")))
#endif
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
//! given_back rdi given back read none write none counts no
N char *given_back(char *p) { sink++; return p; }
//! either_one rdi given back read none write none counts no
//! either_one rsi given back read none write none counts no
N char *either_one(char *p, char *q, long n) { sink++; return n & 1 ? p : q; }
/* Whoever calls goes on from the result. */
//! read_through rdi read 4 write none counts no
N long read_through(char *p) { return given_back(p)[3]; }
//! written_after rdi given back read none write 1 counts no
N char *written_after(char *p) { char *q = given_back(p); q[0] = 1; return q; }
//! kept_after rdi unknown
N long kept_after(char *p) { kept = given_back(p); return ++sink; }
//! further_after rdi unknown
N char *further_after(char *p) { return given_back(p) + 1; }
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
//! copy_given rdi given back read none write 4 counts no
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

/* Loops: a bound that the code shows, and texts whose every byte is tested before the next is read. */
//! length_by_pointer rdi read text write none counts no
N long length_by_pointer(const char *s) { const char *p = s; while (*p) p++; return p - s; }
//! length_by_index rdi read text write none counts no
N long length_by_index(const char *s) { long i = 0; while (s[i]) i++; return i; }
//! count_of_a rdi read text write none counts no
N long count_of_a(const char *s) { long n = 0; for (; *s; s++) n += *s == 'a'; return n; }
//! same_texts rdi read text write none counts no
//! same_texts rsi read text write none counts no
N int same_texts(const char *a, const char *b) { while (*a && *a == *b) a++, b++; return *a - *b; }
//! begins_with rsi read text write none counts no
N int begins_with(const char *s, const char *prefix) { long i = 0; int v = *prefix;
    while (v) { if (s[i] != v) return 0; v = prefix[++i]; } return 1; }
//! length_in_twos rdi read text write none counts no
N long length_in_twos(const char *s) { long i = 0; for (;; i += 2) { if (!s[i]) return i; if (!s[i + 1]) return i + 1; } }
//! upper rdi read text write text counts no
N void upper(char *s) { for (; *s; s++) if (*s >= 'a' && *s <= 'z') *s -= 32; sink++; }
//! hash_text rdi read text write none counts no
N unsigned long hash_text(const char *s) { unsigned long h = 5381; for (; *s; s++) h = h * 33 + (unsigned char)*s; return h; }
//! first_then_rest rdi read text write none counts no
N long first_then_rest(const char *s) { if (s[0] != '-' || s[1] != '-') return 0; long i = 2; while (s[i] && s[i] != '=') i++; return i; }
//# one_past rdi no
N long one_past(const char *s) { long i = 0; while (s[i]) i++; return s[i + 1]; }
//! capital rdi read any write 1 counts no
N long capital(char *s) { s[0] = 'A'; long i = 0; while (s[i]) i++; return i; }
//! sum_of rdi read times rsi 64 zero 8 0 write none counts no
N long sum_of(const long *p, long n) { long s = 0;
    /* Vectorised and unrolled loops are not yet told how far. */
#pragma clang loop vectorize(disable) unroll(disable)
    for (long i = 0; i < n; i++) s += p[i]; return s; }
//! sum_of_ints rdi read times rsi 32 sign 4 0 write none counts no
N long sum_of_ints(const int *p, int n) { long s = 0;
#pragma clang loop vectorize(disable) unroll(disable)
    for (int i = 0; i < n; i++) s += p[i] ^ i; return s; }
//! fill_down rdi read none write times rsi 64 zero 1 0 counts no
N void fill_down(char *p, long n) {
#pragma clang loop unroll(disable)
    while (n > 0) { ((volatile char *)p)[--n] = (char)n; } sink++; }
//! write_out_all rsi read times rdx 64 zero 1 0 write none counts no
N long write_out_all(int fd, const char *buf, long count) { long done = 0; while (count > 0) {
    long w = write(fd, buf, count); if (w <= 0) return -1; done += w; buf += w; count -= w; } return done; }
//! eight rdi read 64 write none counts no
N long eight(const long *p) { long s = 0; for (int i = 0; i < 8; i++) s = s * 3 + p[i]; return s; }
//! up_to rdi read times rsi 64 zero 1 0 write none counts no
N long up_to(const char *p, size_t n) { size_t i = 0; while (i < n && p[i]) i++; return i; }
//! table_walk rdi read text write none counts no
static const unsigned char kind[256] = { ['a'] = 1, ['b'] = 1 };
N long table_walk(const unsigned char *s) { long n = 0; while (kind[*s]) s++, n++; return n; }
//! after_slash rdi read text write none counts no
N long after_slash(const char *s) { const char *p = strrchr(s, '/'); if (p) return p[1]; return 0; }

/* Further arguments that go to the library as a list. */
//! say rdi read text write none counts no
N void say(const char *pattern, ...) { va_list a; va_start(a, pattern); vprintf(pattern, a); va_end(a); sink++; }
//! say_to rsi read text write none counts no
N void say_to(int x, const char *pattern, ...) { va_list a; va_start(a, pattern); vfprintf(stderr, pattern, a); va_end(a); sink += x; }
//! say_into rdx read text write none counts no
N int say_into(char *to, size_t n, const char *pattern, ...) { va_list a; va_start(a, pattern); int r = vsnprintf(to, n, pattern, a); va_end(a); return r; }
//! say_kept rdi unknown
N void say_kept(const char *pattern, ...) { va_list a; kept = (char *)pattern; va_start(a, pattern); vprintf(pattern, a); va_end(a); }
//! passed_on rdi read text write none counts no
//! passed_on rsi read 24 write 24 counts no
N void passed_on(const char *pattern, va_list a) { vprintf(pattern, a); sink++; }
//! says rdi read text write none counts no
N void says(const char *name) { say("%d\n", 1); puts(name); sink++; }

/* A callee that takes half of an address: what becomes of it there is not followed. */
N long low_half(unsigned x) { return x & 255; }
//! narrowed rdi unknown
N long narrowed(const char *p) { return low_half((unsigned)(long)p) + p[0]; }

/* A text that begins one byte later: p[0] may be the zero that ends the text at p. */
//! from_second rdi read any write none counts no
N long from_second(const char *p) { long n = 0; for (const char *q = p + 1; *q; q++) n += *q; return n; }

/* A loop with two ways in, on which its two counters do not start alike. */
//! two_starts rdi read none write any counts no
AS_WRITTEN void two_starts(char *p, int w) {
    long i = 0, j;
    if (w) { j = 100; goto again; }
    j = 0;
again:
    if (i < 10) { p[j] = 1; i++; j++; goto again; }
}

//! length_from_second rdi read any write none counts no
N long length_from_second(const char *p) { return strlen(p + 1) + 1; }

/* One of two slots of the frame is handed on, chosen without a branch. */
//! either rdi unknown
//! either rsi unknown
N void keeps_one(char **x) { kept = *x; }
BARE long either(char *p, char *q, int c) { char *a = p, *b = q; keeps_one(c ? &a : &b); return ++sink; }

/* The same without a call: what is loaded through the chosen address is what was in the slot. */
//! one_of_two rdi unknown
//! one_of_two rsi unknown
BARE long one_of_two(char *p, char *q, int c) {
    char *volatile a = p, *volatile b = q;
    char *volatile *s = c ? &a : &b;
    kept = *s;
    return ++sink;
}

/* These return a number so that no address of the frame is left where a result would be.

   Further ways in which the address of a slot comes about or goes elsewhere: the slot holds p in each, and somebody
   gets to read it. */
/* Two of them put away with one instruction. */
struct two { char **a, **b; } held;
N void keep_two(void) { kept = *held.a; kept = *held.b; sink++; }
//! both_slots rdi unknown
//! both_slots rsi unknown
BARE long both_slots(char *p, char *q) { char *a = p, *b = q; held.a = &a; held.b = &b; keep_two(); held.a = 0; held.b = 0; return ++sink; }
/* Changed places with what was there. */
char **swapped;
N void keep_swapped(void) { kept = *swapped; sink++; }
//! exchanged_in rdi unknown
BARE long exchanged_in(char *p) { char *a = p; __atomic_exchange_n(&swapped, &a, __ATOMIC_SEQ_CST); keep_swapped(); swapped = 0; return ++sink; }
/* A place in an array of the frame, rounded to a boundary with a mask. */
//! rounded rdi unknown
BARE long rounded(char *p) {
    char room[128];
    char **m = (char **)(((uintptr_t)room + 63) & ~(uintptr_t)63);
    *m = p;
    keeps_one(m);
    return ++sink;
}
/* The address is put into the frame as one value and read back as two halves. */
//! in_halves rdi unknown
BARE long in_halves(char *p) {
    char *a = p;
    union { char **whole; uint32_t half[2]; } u;
    u.whole = &a;
    __asm__ volatile("" : : "r"(&u) : "memory");
    uint64_t low = u.half[0], high = u.half[1];
    keeps_one((char **)(uintptr_t)(high << 32 | low));
    return ++sink;
}
/* A structure that holds it is copied elsewhere as a whole. */
struct big { char **slot; long rest[40]; } big_one;
N void keep_big(void) { kept = *big_one.slot; sink++; }
//! copied_whole rdi unknown
BARE long copied_whole(char *p) {
    char *a = p;
    struct big s = { &a, { 1 } };
    memcpy(&big_one, &s, sizeof s);
    keep_big();
    big_one.slot = 0;
    return ++sink;
}
/* One of several addresses of the frame, by an index. */
//! by_index rdi unknown
//! by_index rsi unknown
BARE long by_index(char *p, char *q, int i) { char *a = p, *b = q; char **v[2] = { &a, &b }; keeps_one(v[i & 1]); return ++sink; }
/* An index that may be negative, from the middle of an array of the frame. */
//! below_the_base rdi unknown
BARE long below_the_base(char *p, long i) { char *v[3] = { p, 0, 0 }; keeps_one(v + 2 + i); return ++sink; }

/* A pointer that goes down round a loop, and what is read lies a step below it. */
//! walking_down rdi unknown
BARE long walking_down(char *p, long n) {
    char *v[8] = { p, 0, 0, 0, 0, 0, 0, 0 };
    __asm__ volatile("" : : "r"(v) : "memory");
    char **x = v + 8;
    for (long i = 0; i < n; i++) {
        kept = *(x - 2);
        x--;
        __asm__ volatile("" : : : "memory");
    }
    return ++sink;
}

/* An address that got out may be moved down again, to what lies in front of it in the same array. */
char **lowered;
BARE long keeps_lowered(void) { __asm__ volatile("" : : : "memory"); return ++sink; }
//! take_middle rdi read times rsi 32 sign 8 8 before write none counts no
N long take_middle(const long *mid, int i) { return mid[i]; }
//! below_kept rdi unknown
BARE long below_kept(char *p) {
    char *s[3] = { 0, p, 0 };
    lowered = s + 2;
    keeps_lowered();
    long v = lowered[-1][0];
    lowered = 0;
    return v + ++sink;
}
//! below_loaded rdi unknown
BARE long below_loaded(char *p, char *q, long i) {
    char *s[4] = { 0, 0, 0, 0 };
    char **h[2] = { s + 2, s + 2 };
    __asm__ volatile("" : : "r"(h), "r"(s) : "memory");
    char **w = h[i & 1];
    __asm__ volatile("" : : "r"(w) : "memory");
    s[1] = p;
    __asm__ volatile("" : : "r"(s) : "memory");
    if (w > s && !*w) w--;
    return (*w ? (*w)[1] : 0) + ++sink;
}

int main(int argc, char **argv) {
    char buf[128]; long l[8]; int i[64] = {0};
    sink += text_length(argv[0]) + compared(argv[0]) + third(i) + in_front(argv[0] + 1) + by_byte(i, argc);
    printed("x", argc); precise("y", buf, argc); cleared(l); by_mask(buf, argc); sink += if_given(argv[0]);
    sink += never_used(buf, 1) + only_compared(buf, buf + 3); stored(buf); sink += *given_back(buf);
    { char one[8] = "abcdefg", two[8] = "1234567"; sink += *either_one(one, two, argc) + read_through(one) + *written_after(two) + kept_after(one) + *further_after(two); }
    through_pointer(buf); sink += measured_from(buf); shifted(l); sink += added(i); itself(l, argc); grows(buf, argc);
    counted_by(buf, 8); fixed_count(buf); passed_count(buf, 8); int_count(i, argc); copied(buf, argv[0], argc);
    sink += through_local(argv[0]); written_out(buf, 3); sink += whole(l);
    sink += walked(l, argc) + between(l, l + argc) + or_nothing(l) + same(buf, argv[0]) + hashed(buf);
    sink += apart_by(buf, argv[0]) + handed_to_same(buf) + handed_to_walk(l) + length_of(argc, buf);
    sink += is_none(i) + is_none_too(i) + before_end(buf, argc) + behind_itself(buf, argc);
    sink += (long)copy_given(buf, apart) + copy_compared(buf, apart) + found(buf) + found_after(buf) + found_there(buf, apart);
    copied_apart(buf, argc); sink += changed_apart(buf, argc); low_byte(buf); sink += aligned(buf, buf + argc);
    sink += length_by_pointer(argv[0]) + length_by_index(argv[0]) + count_of_a(argv[0]) + same_texts(argv[0], argv[0]);
    sink += begins_with(argv[0], "x") + length_in_twos(argv[0]) + hash_text(argv[0]) + first_then_rest(argv[0]) + one_past(argv[0]);
    upper(buf); sink += capital(buf); sink += sum_of(l, argc) + sum_of_ints(i, argc) + eight(l) + up_to(buf, argc);
    fill_down(buf, argc); sink += write_out_all(1, buf, argc) + table_walk((const unsigned char *)argv[0]) + after_slash(argv[0]);
    say("%d %s\n", argc, buf); say_to(1, "%d\n", 2); sink += say_into(buf, 8, "%d", argc); say_kept("x");
    { va_list none; memset(&none, 0, sizeof none); if (argc > 100) passed_on("x", none); }
    says(buf);
    sink += narrowed(buf);
    sink += from_second(buf);
    static char wide[200];
    two_starts(wide, argc);
    either(buf, buf, argc);
    both_slots(buf, buf);
    exchanged_in(buf);
    rounded(buf);
    in_halves(buf);
    copied_whole(buf);
    by_index(buf, buf, argc);
    below_the_base(buf, -2);
    walking_down(buf, argc);
    one_of_two(buf, buf, argc);
    sink += length_from_second(buf);
    return sink;
}
