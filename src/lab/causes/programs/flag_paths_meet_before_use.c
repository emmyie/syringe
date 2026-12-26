// A variable that a loop sets only on some rounds is kept in a register, with a flag that says whether it was set.
// Behind the loop the flag is tested, and the path where it is not set reads the variable from memory instead; then
// the two paths meet and the value is used. Where the use sits behind the test, it is understood; here it is where
// the paths meet, and the register's value from before the function counts as used.
#include <stdio.h>
unsigned char mark, limit = 9, factor = 3;
unsigned total;
long edge[4];
__attribute__((noinline)) void scan(const unsigned *item, unsigned n, long k) {
    for (unsigned i = 0; i < (n & 15); i++) {
        if (item[i] & 0x40) {
            if (k > edge[i & 3]) { total -= i; mark = factor * item[i]; }
        } else
            mark = item[i] < limit;
    }
    unsigned v = mark;
    edge[n & 3] += v * 3 + total;
    edge[(n + 1) & 3] ^= v + k;
    total += v * v + edge[v & 3];
    edge[(v + 2) & 3] -= total * k;
}
int main(void) {
    unsigned a[4] = {1, 0x42, 20, 0x43};
    scan(a, 4, 200);
    printf("%u %u %ld %ld\n", mark, total, edge[0], edge[3]);
    scan(a, 1, -900000);
    printf("%u %u %ld %ld\n", mark, total, edge[1], edge[2]);
    scan(a, 0, 1);
    printf("%u %u %ld %ld\n", mark, total, edge[1], edge[2]);
    return 0;
}
