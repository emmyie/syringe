// The index is cut to 3 bits, waits in a stack slot over a loop that needs every register, and picks one of
// eight cases with no range check.
#include <stdio.h>
int hue, tone;
__attribute__((noinline)) void poke(int *p) { if (p) ++*p; }
__attribute__((noinline)) int route(int k, int n) {
    unsigned which = k & 7;
    int acc = 1;
    for (int i = 0; i < n; i++) {
        __asm__ volatile("" ::: "rax", "rbx", "rcx", "rdx", "rsi", "rdi", "r8", "r9", "r10", "r11", "r12", "r13", "r14", "r15");
        poke(&hue);
    }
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
int main(void) { for (int i = 0; i < 16; i++) printf("%d ", route(i, i & 3)); puts(""); return 0; }
