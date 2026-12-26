// GCC writes out a memset of a variable length, and its last eight bytes as -8(dst, count). dst is text + 2, so that
// address is text - 6 + count: it lies in front of the array. Without symbols the C gives the whole array that lower
// name, which belongs to what lies in front, and there is no warning.
#include <stdio.h>
#include <string.h>
int first[4] = {1};
unsigned short text[8] = {10, 77, 31, 74, 66, 13, 17, 93};

__attribute__((noinline)) unsigned long f(unsigned p) {
    memmove(text + 6, text, 2 * sizeof(text[0]));
    unsigned long sum = text[p % 8];
    memset(text + 1, 3, (p % 8) * sizeof(text[0]));
    return sum * 31 + text[p % 8];
}

int main(void) {
    first[0] = 5;
    unsigned long a = f(7);
    printf("%lu %d %d %d\n", a, text[1], text[7], first[0]);
    return 0;
}
