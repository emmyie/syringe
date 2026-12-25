// The index is cut to 3 bits before a loop and the switch comes after it. All eight cases exist, so there is no
// range check: the bound has to be carried across the loop.
#include <stdio.h>
int hue, tone;
__attribute__((noinline)) void poke(int *p) { if (p) ++*p; }
__attribute__((noinline)) int route(int k, int n) {
    unsigned which = (k & 7) ^ 4;
    int acc = 1;
    for (int i = 0; i < n; i++) poke(&hue);
        switch (which) {
        case 0: poke(&hue); acc += tone; break;
        case 1: poke(&tone); acc *= 3; break;
        case 2: hue = acc; poke(&hue); break;
        case 3: acc -= 9; poke(0); break;
        case 4: tone = acc ^ 5; poke(&tone); break;
        case 5: acc = hue + 2; poke(&hue); break;
        case 6: acc <<= 2; poke(&hue); break;
        case 7: acc = -acc; poke(&tone); break;
        }
    return acc + hue + tone;
}
int main(void) { for (int i = 0; i < 16; i++) printf("%d ", route(i, 3)); puts(""); return 0; }
