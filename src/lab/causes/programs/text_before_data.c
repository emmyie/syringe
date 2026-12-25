// A string that the program prints is followed in the constant data by a large table. The string ends at its
// zero byte.
#include <stdio.h>
extern const unsigned char bulk_data[8192];
__attribute__((noinline)) void announce(const char *what, long x) { printf("%s %ld\n", what, x); }
__attribute__((noinline)) void report(long x) { announce("value", x); }
int main(void) { report(12); return bulk_data[0] - 7; }
