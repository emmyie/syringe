// All eight cases, no range check; one case leaves the index register with a smaller range. The mask in front of
// the jump bounds the index on every way.
#include <stdio.h>
int hue;
__attribute__((noinline)) int route(unsigned x, int n) {
    for (int i = 0; i < n; i++) {
        switch (x & 7) {
        case 0: hue += 1; break;
        case 1: hue += 3; break;
        case 2: x &= 15; x >>= 1; break;
        case 3: hue += 7; break;
        case 4: hue ^= 9; break;
        case 5: hue *= 5; break;
        case 6: hue -= 2; break;
        case 7: hue += i; break;
        }
    }
    return x + hue;
}
int main(void) { for (int i = 0; i < 16; i++) printf("%d ", route(i * 5, i & 3)); puts(""); return 0; }
