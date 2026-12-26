// A register holds a whole number whatever a function returns. If all its callers are seen and none looks at the upper
// bits, the result is as narrow as that, and if none looks at all, there is none. But not for one that is also called
// through a pointer, or whose caller hands the result on to somebody who looks at more.
#include <stdio.h>
#define N __attribute__((noinline))
long kept[8];
unsigned at;
N long put(long v) { kept[at & 7] = v; at++; return v * 3 + at; }              // nobody looks
N long half(long a, long b) { return a * b + (a >> 3); }                       // 32 bits
N long low(long a) { return a * 0x101 + 7; }                                   // 8 bits
N long whole(long a) { return a * 0x100000001L; }                              // all
N long on(long a) { return half(a, 9); }                                       // hands on, 32 bits
N long far_on(long a) { return whole(a + 1); }                                 // hands on, all
N long down(long n) { return n < 2 ? put(n) : down(n - 1); }                   // only hands to itself
N long pointed(long a) { kept[a & 7]++; return a << 33; }                                     // also through a pointer
long (*volatile table[1])(long) = { pointed };
N int user(long a) {
    put(a);
    down(a & 15);
    pointed(a);
    unsigned x = (unsigned)half(a, a + 1) ^ (unsigned)on(a);
    if ((unsigned char)low(a) > 100) x += 5;
    return (int)x;
}
N long wide(long a) { return whole(a) ^ far_on(a) ^ table[0](a); }
int main(void) {
    for (long i = -3; i < 40; i += 7) printf("%d %lx\n", user(i * 12345), wide(i));
    for (int i = 0; i < 8; i++) printf("%ld ", kept[i]);
    printf("%u\n", at);
    return 0;
}
