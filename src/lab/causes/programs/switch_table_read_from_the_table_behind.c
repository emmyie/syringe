// Cases -8 to -2 and no default: gcc reads price's table as 0x402018 + x, which is where the table of tax begins.
// The index is never near 0 there, and nothing in the code says so.
#include <stdio.h>
__attribute__((noinline)) unsigned char tax(long x) {
    switch (x) {
    case 0: return 5;
    case 1: return 180;
    case 2: return 7;
    case 3: return 90;
    case 4: return 201;
    case 5: return 3;
    case 6: return 77;
    case 7: return 12;
    default: __builtin_unreachable();
    }
}
__attribute__((noinline)) unsigned char price(long x) {
    switch (x) {
    case -8: return 49;
    case -7: return 246;
    case -6: return 11;
    case -5: return 230;
    case -4: return 36;
    case -3: return 41;
    case -2: return 50;
    default: __builtin_unreachable();
    }
}
int main(void) {
    printf("%d %d %d\n", price(-8), price(-2), tax(1));
    return 0;
}
