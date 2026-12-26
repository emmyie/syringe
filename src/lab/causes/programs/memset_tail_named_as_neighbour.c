// GCC writes out a memset of a variable length, and its last eight bytes as -8(dst, count). dst is text + 3, so the
// address in the C is text - 5 + count: it keeps the name of first, which lies in front, and no warning is given.
#include <stdio.h>
#include <string.h>
char text[16];
long first[2];      // GCC lays it in front of text

__attribute__((noinline)) void f(unsigned p) { memset(text + 3, 1, p % 14); }

int main(void) {
    first[0] = 5;
    f(9);
    printf("%d %d %d %ld\n", text[3], text[11], text[12], first[0]);
    return 0;
}
