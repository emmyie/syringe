// relay() passes a pointer on without touching it, to a function with a hard switch. If that function is not
// understood, the argument must not get lost in silence.
#include <stdio.h>
int hue;
__attribute__((noinline)) void poke(int *p) { if (p) ++*p; }
__attribute__((noinline)) int route(int n, int *out) {
    unsigned which = (*out & 7) ^ 4;
    for (int i = 0; i < n; i++) poke(&hue);
    switch (which) {
    case 0: poke(&hue); *out = 1; break;
    case 1: poke(out); *out *= 3; break;
    case 2: *out = hue; poke(&hue); break;
    case 3: *out -= 9; poke(0); break;
    case 4: *out ^= 5; poke(out); break;
    case 5: *out = hue + 2; poke(&hue); break;
    case 6: *out <<= 2; poke(&hue); break;
    case 7: *out = -*out; poke(out); break;
    }
    return *out + hue;
}
__attribute__((noinline)) int relay(int n, int *out) { return route(n & 3, out) + 1; }
int main(void) { int cell = 6; int got = relay(2, &cell); printf("%d %d\n", got, cell); return 0; }
