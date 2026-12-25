// One of two ways into the switch gives the index a smaller range, and the range check can never be taken. The
// ways do not agree on the bound.
#include <stdio.h>
int hue, tone;
__attribute__((noinline)) int route(int k, int flip) {
    int r = 1;
    if (flip & 1) k = flip & 2;
    switch (k & 7) {
    case 0: r = k + tone; break;
    case 1: r = k * 3; break;
    case 2: hue = k; break;
    case 3: r = k - 9; break;
    case 4: tone = k ^ 5; break;
    case 5: r = hue + 2; break;
    case 6: r = k << 2; break;
    case 7: r = -k; break;
    }
    return r + hue + tone;
}
int main(void) { for (int i = 0; i < 16; i++) printf("%d ", route(i, i)); puts(""); return 0; }
