// A switch in a loop with no range check. Every way masks the index for the next round but one, which adds: the
// bound has to follow an addition around a loop.
#include <stdio.h>
int hue;
__attribute__((noinline)) int route(unsigned k, int n) {
    unsigned which = k & 7;
    for (int i = 0; i < n; i++) {
        switch (which) {
        case 0: hue += 1; break;
        case 1: hue += 3; break;
        case 2: hue += 5; break;
        case 3: hue += 7; which = (hue > i) + 2; break;
        case 4: hue += 9; break;
        case 5: hue += 11; break;
        case 6: hue += 13; which = (hue ^ i) & 7; break;
        case 7: hue += 15; break;
        }
    }
    return which + hue;
}
int main(void) { for (int i = 0; i < 16; i++) printf("%d ", route(i * 5, i & 3)); puts(""); return 0; }
