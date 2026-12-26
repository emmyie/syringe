// The switch index is spilled, a loop with a call follows, and one case reads a local array at a computed
// index. That one read makes the engine treat every slot of the frame as reachable by every callee, so the
// bound of the index is lost at the call. With a fixed value in that case it is answered.
#include <stdio.h>
int ticks;
__attribute__((noinline)) void tick(void) { ticks++; }
__attribute__((noinline)) int choose(int x, int rounds, int a, int b, int c) {
    int cells[16];
    for (int i = 0; i < 16; i++) cells[i] = a + i;
    int kind = x & 7, d = a * 3, e = b * 5, f = c * 7;
    for (int i = 0; i < rounds; i++) {
        tick();
        a += b; b ^= c; c += d; d ^= e; e += f; f ^= a;
    }
    switch (kind) {
    case 0: return a;
    case 1: return b - e;
    case 2: tick(); return c * f;
    case 3: return d ^ a;
    case 4: tick(); return e + c;
    case 5: return f - a;
    case 6: return d * b;
    default: return cells[b & 15];
    }
}
int main(void) { for (int k = 0; k < 9; k++) printf("%d ", choose(k, 3, 1, 2, 3)); printf("%d\n", ticks); return 0; }
