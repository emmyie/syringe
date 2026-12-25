// The function called is given the address of one member and writes another one before it. What the caller stored
// there does not say what the switch finds.
#include <stddef.h>
#include <stdio.h>
struct link { long next; };
struct item { int kind; int pad; struct link link; };
volatile int noise;
__attribute__((noinline)) void retag(struct link *l, int kind) {
    if (kind > 0) ((struct item *)((char *)l - offsetof(struct item, link)))->kind = kind;
}
__attribute__((noinline)) int route(int kind) {
    struct item it;
    it.kind = 1;
    retag(&it.link, kind);
    switch (it.kind) {
    case 0: noise += 3; return 10;
    case 1: noise ^= 5; return 11;
    case 2: noise -= 7; return 12;
    case 3: noise *= 9; return 13;
    case 4: noise |= 11; return 14;
    case 5: noise &= 13; return 15;
    case 6: noise += 15; return 16;
    default: return 99;
    }
}
int main(void) { for (int i = 0; i < 8; i++) printf("%d ", route(i)); puts(""); return 0; }
