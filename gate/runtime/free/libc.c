/* The little C library of the ARM64 test programs, so that no ARM64 system files are needed. Programs built with
   it start at _start, talk to Linux directly and are run under an emulator. Compile with -ffreestanding and
   -fno-builtin, so that the functions here are not turned into calls to themselves. */
#include <stddef.h>
#include <stdint.h>
#include "stdio.h"
#include "stdlib.h"
#include "string.h"
#include "unistd.h"
#include "fcntl.h"
#include "sys/mman.h"

static char **environment;

int main(int, char **);
_Noreturn void gate_start(long argc, char **argv);

__asm__(".text\n"
        ".globl _start\n"
        ".type _start, %function\n"
        "_start:\n"
        "    mov x29, #0\n"
        "    mov x30, #0\n"
        "    ldr x0, [sp]\n"
        "    add x1, sp, #8\n"
        "    bl gate_start\n");

_Noreturn void gate_start(long argc, char **argv)
{
    environment = argv + argc + 1;
    _exit(main((int)argc, argv));
}

static long system_call(long number, long a, long b, long c)
{
    register long x8 __asm__("x8") = number;
    register long x0 __asm__("x0") = a;
    register long x1 __asm__("x1") = b;
    register long x2 __asm__("x2") = c;
    __asm__ volatile("svc #0" : "+r"(x0) : "r"(x8), "r"(x1), "r"(x2) : "memory");
    return x0;
}

ssize_t write(int file, const void *data, size_t length) { return system_call(64, file, (long)data, (long)length); }
ssize_t read(int file, void *data, size_t length) { return system_call(63, file, (long)data, (long)length); }
int close(int file) { return (int)system_call(57, file, 0, 0); }
int mprotect(void *at, size_t size, int protection) { return (int)system_call(226, (long)at, (long)size, protection); }

/* openat from the current folder. Only for reading: there is no mode to give. */
int open(const char *path, int flags)
{
    long file = system_call(56, -100, (long)path, flags);
    return file < 0 ? -1 : (int)file;
}

_Noreturn void _exit(int code)
{
    for (;;)
        system_call(94, code, 0, 0);
}

void *memcpy(void *to, const void *from, size_t size)
{
    unsigned char *d = to;
    const unsigned char *s = from;
    while (size--)
        *d++ = *s++;
    return to;
}

void *memmove(void *to, const void *from, size_t size)
{
    unsigned char *d = to;
    const unsigned char *s = from;
    if ((uintptr_t)d <= (uintptr_t)s)
        return memcpy(to, from, size);
    while (size--)
        d[size] = s[size];
    return to;
}

void *memset(void *to, int value, size_t size)
{
    unsigned char *d = to;
    while (size--)
        *d++ = (unsigned char)value;
    return to;
}

int memcmp(const void *a, const void *b, size_t size)
{
    const unsigned char *x = a, *y = b;
    for (size_t i = 0; i < size; i++)
        if (x[i] != y[i])
            return x[i] < y[i] ? -1 : 1;
    return 0;
}

char *getenv(const char *name)
{
    for (char **entry = environment; *entry; entry++) {
        size_t i = 0;
        while (name[i] && (*entry)[i] == name[i])
            i++;
        if (!name[i] && (*entry)[i] == '=')
            return *entry + i + 1;
    }
    return NULL;
}

/* Decimal numbers only: that is all the driver is given. */
unsigned long long strtoull(const char *text, char **end, int base)
{
    unsigned long long value = 0;
    (void)base;
    while (*text >= '0' && *text <= '9')
        value = value * 10 + (unsigned)(*text++ - '0');
    if (end)
        *end = (char *)text;
    return value;
}

unsigned long strtoul(const char *text, char **end, int base) { return strtoull(text, end, base); }

/* printf for integers, characters, strings and pointers. Anything else prints a mark that no right answer has. */
struct out { char *at; size_t room, length; };

static void put(struct out *o, char c)
{
    if (o->length + 1 < o->room)
        o->at[o->length] = c;
    o->length++;
}

int vsnprintf(char *to, size_t room, const char *format, va_list args)
{
    struct out o = {to, room, 0};
    while (*format) {
        if (*format != '%') {
            put(&o, *format++);
            continue;
        }
        format++;
        int left = 0, zero = 0, plus = 0, space = 0, hash = 0, width = 0, precision = -1, size = 0;
        for (;; format++) {
            if (*format == '-') left = 1;
            else if (*format == '0') zero = 1;
            else if (*format == '+') plus = 1;
            else if (*format == ' ') space = 1;
            else if (*format == '#') hash = 1;
            else break;
        }
        if (*format == '*') {
            width = va_arg(args, int);
            if (width < 0) { left = 1; width = -width; }
            format++;
        } else
            while (*format >= '0' && *format <= '9')
                width = width * 10 + (*format++ - '0');
        if (*format == '.') {
            format++;
            precision = 0;
            if (*format == '*') { precision = va_arg(args, int); format++; }
            else
                while (*format >= '0' && *format <= '9')
                    precision = precision * 10 + (*format++ - '0');
        }
        for (;; format++) {
            if (*format == 'h') size--;
            else if (*format == 'l' || *format == 'j' || *format == 'z' || *format == 't') size++;
            else break;
        }
        char conversion = *format ? *format++ : 0;
        char digits[72];
        const char *text = digits, *prefix = "";
        int length = 0, number = 0;
        if (conversion == '%') {
            put(&o, '%');
            continue;
        } else if (conversion == 'c') {
            digits[0] = (char)va_arg(args, int);
            length = 1;
        } else if (conversion == 's') {
            text = va_arg(args, const char *);
            if (!text)
                text = "(null)";
            while ((precision < 0 || length < precision) && text[length])
                length++;
        } else if (conversion == 'd' || conversion == 'i' || conversion == 'u' || conversion == 'x'
                   || conversion == 'X' || conversion == 'o' || conversion == 'p') {
            unsigned long long value;
            unsigned base = conversion == 'x' || conversion == 'X' || conversion == 'p' ? 16 : conversion == 'o' ? 8 : 10;
            number = 1;
            if (conversion == 'p') {
                value = (uintptr_t)va_arg(args, void *);
                prefix = "0x";
            } else if (conversion == 'd' || conversion == 'i') {
                long long v = size > 0 ? va_arg(args, long long) : va_arg(args, int);
                if (size == -1) v = (short)v;
                if (size <= -2) v = (signed char)v;
                value = v < 0 ? 0ULL - (unsigned long long)v : (unsigned long long)v;
                prefix = v < 0 ? "-" : plus ? "+" : space ? " " : "";
            } else {
                value = size > 0 ? va_arg(args, unsigned long long) : va_arg(args, unsigned);
                if (size == -1) value = (unsigned short)value;
                if (size <= -2) value = (unsigned char)value;
                if (hash && value)
                    prefix = conversion == 'x' ? "0x" : conversion == 'X' ? "0X" : "";
            }
            const char *table = conversion == 'X' ? "0123456789ABCDEF" : "0123456789abcdef";
            char *end = digits + sizeof digits, *at = end;
            while (value) {
                *--at = table[value % base];
                value /= base;
            }
            int wanted = precision < 0 ? 1 : precision;
            if (conversion == 'o' && hash && wanted <= end - at)
                wanted = (int)(end - at) + 1;
            while (end - at < wanted && at > digits)
                *--at = '0';
            text = at;
            length = (int)(end - at);
        } else {
            text = "[unsupported conversion]";
            while (text[length])
                length++;
        }
        int prefixed = 0;
        while (prefix[prefixed])
            prefixed++;
        int fill = width - length - prefixed;
        int zeros = number && zero && !left && precision < 0;
        if (!left && !zeros)
            while (fill-- > 0)
                put(&o, ' ');
        for (int i = 0; i < prefixed; i++)
            put(&o, prefix[i]);
        if (zeros)
            while (fill-- > 0)
                put(&o, '0');
        for (int i = 0; i < length; i++)
            put(&o, text[i]);
        while (fill-- > 0)
            put(&o, ' ');
    }
    if (room)
        to[o.length < room ? o.length : room - 1] = 0;
    return (int)o.length;
}

int snprintf(char *to, size_t room, const char *format, ...)
{
    va_list args;
    va_start(args, format);
    int length = vsnprintf(to, room, format, args);
    va_end(args);
    return length;
}

/* What the compiler calls for division of 128-bit numbers. */
typedef unsigned __int128 u128;

static u128 divide(u128 a, u128 b, u128 *rest)
{
    u128 quotient = 0, r = 0;
    if (!b)
        __builtin_trap();
    for (int i = 127; i >= 0; i--) {
        r = (r << 1) | ((a >> i) & 1);
        if (r >= b) {
            r -= b;
            quotient |= (u128)1 << i;
        }
    }
    *rest = r;
    return quotient;
}

u128 __udivti3(u128 a, u128 b) { u128 r; return divide(a, b, &r); }
u128 __umodti3(u128 a, u128 b) { u128 r; divide(a, b, &r); return r; }

__int128 __divti3(__int128 a, __int128 b)
{
    u128 r, q = divide(a < 0 ? -(u128)a : (u128)a, b < 0 ? -(u128)b : (u128)b, &r);
    return (__int128)((a < 0) != (b < 0) ? -q : q);
}

__int128 __modti3(__int128 a, __int128 b)
{
    u128 r;
    divide(a < 0 ? -(u128)a : (u128)a, b < 0 ? -(u128)b : (u128)b, &r);
    return (__int128)(a < 0 ? -r : r);
}
