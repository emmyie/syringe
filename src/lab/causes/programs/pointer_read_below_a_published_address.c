// A pointer that is handed in is kept in a local array, and only the address behind it gets out, through a global. Who
// reads the global goes down one and reads or writes through the pointer. So the function does read or write through its
// parameter, though it never does so itself. A caller that believes otherwise drops what the callee reads, or keeps the
// old value of what it writes.
// The decompiler was silently wrong here when it thought such an address reaches upward only.
#include <stdio.h>
char *const *volatile held_text;
long **volatile held_long;
__attribute__((noinline)) long from_held(void) { const char *t = held_text[-1]; return t[0] + 3 * t[5]; }
__attribute__((noinline)) long read_held(void) { long *t = held_long[-1]; return t[0] * 10 + t[1]; }
__attribute__((noinline)) void into_held(long v) { held_long[-1][1] = v; }

__attribute__((noinline)) long reads_text(char *p) { char *s[3]; s[0] = 0; s[1] = p; s[2] = 0; held_text = &s[2]; long r = from_held(); held_text = 0; return r; }
__attribute__((noinline)) long reads(long *p) { long *s[3]; s[0] = 0; s[1] = p; s[2] = 0; held_long = &s[2]; long r = read_held(); held_long = 0; return r; }
__attribute__((noinline)) void writes(long *p, long v) { long *s[3]; s[0] = 0; s[1] = p; s[2] = 0; held_long = &s[2]; into_held(v); held_long = 0; }

__attribute__((noinline)) long asks_text(long x) { return reads_text("abcdefgh") + x; }
__attribute__((noinline)) long asks_read(long x) { long t[2]; t[0] = x; t[1] = 5; return reads(t); }
__attribute__((noinline)) long asks_write(long x) { long t[2]; t[0] = x; t[1] = x * 3; writes(t, x + 100); return t[1] * 1000 + t[0]; }

int main(void) {
    for (long x = -2; x < 4; x++) printf("%ld %ld %ld\n", asks_text(x), asks_read(x), asks_write(x));
    return 0;
}
