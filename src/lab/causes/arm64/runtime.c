/* What a program is linked with to run on ARM64, where there is no C library: a start, printf for %d, %u, %x, %c and %s and
   the same with l, and the functions that a compiler may call. */
#include <stdarg.h>
typedef unsigned long u64;

static long call(long n, long a, long b, long c) {
    register long x8 __asm__("x8") = n, x0 __asm__("x0") = a, x1 __asm__("x1") = b, x2 __asm__("x2") = c;
    __asm__ volatile("svc 0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2) : "memory");
    return x0;
}

int main(void);
void _start(void) { call(94, main(), 0, 0); }

void *memcpy(void *to, const void *from, u64 n) { char *a = to; const char *b = from; while (n--) *a++ = *b++; return to; }
void *memset(void *to, int c, u64 n) { char *a = to; while (n--) *a++ = (char)c; return to; }

static char out[4096];
static u64 used;
static void byte(char c) {
    if (used == sizeof out) call(93, 99, 0, 0);     /* more than any of these programs prints */
    out[used++] = c;
}
static void number(u64 v, unsigned base) {
    char text[24];
    int n = 0;
    do text[n++] = "0123456789abcdef"[v % base]; while (v /= base);
    while (n) byte(text[--n]);
}

int printf(const char *format, ...) {
    va_list list;
    va_start(list, format);
    used = 0;
    for (; *format; format++) {
        if (*format != '%') { byte(*format); continue; }
        int wide = 0;
        for (format++; *format == 'l'; format++) wide = 1;
        if (*format == 'd') {
            long v = wide ? va_arg(list, long) : va_arg(list, int);
            if (v < 0) byte('-');
            number(v < 0 ? -(u64)v : (u64)v, 10);
        } else if (*format == 'u' || *format == 'x') {
            number(wide ? va_arg(list, u64) : va_arg(list, unsigned), *format == 'x' ? 16 : 10);
        } else if (*format == 'c') {
            byte((char)va_arg(list, int));
        } else if (*format == 's') {
            for (const char *s = va_arg(list, const char *); *s; s++) byte(*s);
        } else {
            call(93, 98, 0, 0);                     /* not one that this knows */
        }
    }
    va_end(list);
    call(64, 1, (long)out, (long)used);
    return (int)used;
}
