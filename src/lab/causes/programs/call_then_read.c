// A memory read follows a call whose result is stored only after the read. The read must not be printed in front
// of the call, which changes what is read.
#include <stdio.h>
long tally, newest;
__attribute__((noinline)) long step(long x) { tally++; return x + 1; }
__attribute__((noinline)) void show(long a, long b) { printf("%ld %ld\n", a, b); }
__attribute__((noinline)) void chain(long x) {
    long r = step(x);
    long seen = *(volatile long *)&tally;
    *(volatile long *)&newest = r;
    show(seen, x);
}
int main(void) { chain(10); return 0; }
