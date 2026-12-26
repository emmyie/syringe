/* What every test program is linked with: it writes what the program holds, part by part, as main() asks. On ARM64
 * there is no C library, so the few functions that a compiler may call are here too. */
typedef unsigned long u64;

#ifdef __aarch64__
static long call(long n, long a, long b, long c) {
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2) : "memory");
    return x0;
}
static void put(int fd, const char *s, u64 n) { call(64, fd, (long)s, (long)n); }
int main(void);
void _start(void) { call(94, main(), 0, 0); }
void *memcpy(void *d, const void *s, u64 n) { char *a = d; const char *b = s; while (n--) *a++ = *b++; return d; }
void *memset(void *d, int c, u64 n) { char *a = d; while (n--) *a++ = (char)c; return d; }
void *memmove(void *d, const void *s, u64 n) {
    char *a = d; const char *b = s;
    if (a < b) while (n--) *a++ = *b++; else while (n--) a[n] = b[n];
    return d;
}
int memcmp(const void *x, const void *y, u64 n) {
    const unsigned char *a = x, *b = y;
    for (; n--; a++, b++) if (*a != *b) return *a - *b;
    return 0;
}
#else
long write(int, const void *, u64);
static void put(int fd, const char *s, u64 n) { write(fd, s, n); }
#endif

static char out[1 << 16];
static u64 used;
static void flush(void) { put(1, out, used); used = 0; }
static void byte(char c) { if (used == sizeof out) flush(); out[used++] = c; }
void fz_str(const char *s) { while (*s) byte(*s++); }
void fz_hex(u64 v) {
    int shift = 60;
    byte(' ');
    while (shift && !(v >> shift)) shift -= 4;
    for (; shift >= 0; shift -= 4) byte("0123456789abcdef"[(v >> shift) & 15]);
}

/* The values that the program's functions announce, as one hash and, for finding a difference, the first ones. */
static u64 hash = 14695981039346656037UL, notes;
void fz_note(u64 v) { hash = (hash ^ v) * 1099511628211UL; notes++; }
void fz_end(void) { fz_str("\nnotes"); fz_hex(notes); fz_hex(hash); byte('\n'); flush(); }

struct fz_object { const char *name; const char *at; u64 size; };
extern const struct fz_object fz_objects[];
/* A pointer as the object it points into, which is the same in every build of the program. */
void fz_ptr(const void *p) {
    const char *at = p;
    if (!at) { fz_str(" null"); return; }
    for (const struct fz_object *o = fz_objects; o->name; o++)
        if (at >= o->at && at < o->at + o->size) {
            byte(' '); byte('&'); fz_str(o->name); byte('+'); fz_hex((u64)(at - o->at));
            return;
        }
    fz_str(" elsewhere");
}

#ifdef FZ_TRACE
/* For looking over a program once, before anything is replaced: every step of main() and every function that is
 * called, on standard error. The functions are told by -finstrument-functions. */
static void say(const char *head, u64 v) {
    char text[24];
    int n = 0;
    while (*head) text[n++] = *head++;
    for (int i = 60; i >= 0; i -= 4) text[n++] = "0123456789abcdef"[(v >> i) & 15];
    text[n++] = '\n';
    put(2, text, n);
}
void fz_mark(u64 k) { say("M ", k); }
static void *seen[4096];
static u64 count;
__attribute__((no_instrument_function)) void __cyg_profile_func_enter(void *f, void *from) {
    (void)from;
    for (u64 i = 0; i < count; i++) if (seen[i] == f) return;
    if (count == 4096) return;
    seen[count++] = f;
    say("", (u64)f);
}
__attribute__((no_instrument_function)) void __cyg_profile_func_exit(void *f, void *from) { (void)f; (void)from; }
#else
void fz_mark(u64 k) { (void)k; }
#endif
