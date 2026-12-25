// A 64-bit signed operation on a zero-extended 32-bit value must not become a 32-bit signed one: from 0x80000000
// on the value would turn negative.
#include <stdio.h>
__attribute__((noinline)) int at_least(unsigned a, int b) { return (long)a >= (long)b; }
__attribute__((noinline)) int differs(int a, unsigned b) { return (long)a != (long)b; }
__attribute__((noinline)) long left_over(unsigned a, int b) { return (long)a % (long)b; }
__attribute__((noinline)) long share(unsigned a, int b) { return (long)a / (long)b; }
__attribute__((noinline)) long larger(unsigned a, int b) { return (long)a > (long)b ? (long)a : (long)b; }
int main(void) {
    volatile unsigned top = 0x80000000u, all = 0xffffffffu;
    volatile int none = 0, minus = -1, divisor = -3;
    printf("%d %d %ld %ld %ld\n", at_least(top, none), differs(minus, all), left_over(top, divisor), share(top, divisor),
           larger(top, none));
    return 0;
}
