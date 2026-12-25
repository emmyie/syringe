#include <stdio.h>
#include <string.h>
#include <setjmp.h>
#include <stdlib.h>

struct node { struct node *left, *right; int key; };
static struct node pool[256];
static int used;

__attribute__((noinline)) struct node *insert(struct node *t, int key) {
    if (!t) { t = &pool[used++]; t->key = key; t->left = t->right = 0; return t; }
    if (key < t->key) t->left = insert(t->left, key);
    else if (key > t->key) t->right = insert(t->right, key);
    return t;
}
__attribute__((noinline)) void walk(struct node *t) {
    if (!t) return;
    walk(t->left);
    printf("%d ", t->key);
    walk(t->right);
}
__attribute__((noinline)) int classify(int c) {
    switch (c) {
    case 'a': case 'e': case 'i': case 'o': case 'u': return 1;
    case ' ': case '\t': case '\n': return 2;
    case '0': case '1': case '2': case '3': case '4': return 3;
    default: return 0;
    }
}
__attribute__((noinline)) int machine(const unsigned char *code, int n) {
    int stack[32], sp = 0, pc = 0, acc = 0;
    while (pc < n) {
        switch (code[pc++] & 15) {
        case 0: acc += 1; break;
        case 1: acc -= 1; break;
        case 2: acc *= 3; break;
        case 3: acc /= 2; break;
        case 4: if (sp < 32) stack[sp++] = acc; break;
        case 5: if (sp > 0) acc = stack[--sp]; break;
        case 6: acc ^= 0x55; break;
        case 7: acc <<= 1; break;
        case 8: printf("%d\n", acc); break;
        case 9: return acc;
        case 10: acc = classify(acc & 127); break;
        case 11: abort();
        default: acc += 100; break;
        }
    }
    return acc;
}
__attribute__((noinline)) long collatz(long n) { long k = 0; while (n != 1) { n = n & 1 ? 3 * n + 1 : n / 2; k++; } return k; }
static jmp_buf back;
__attribute__((noinline, noreturn)) static void bail(int v) { longjmp(back, v); }
__attribute__((noinline)) int guarded(int v) { if (v > 3) bail(v); return v; }
__attribute__((constructor)) static void setup(void) { used = 0; }

int main(int argc, char **argv) {
    struct node *root = 0;
    for (int i = 0; i < 50; i++) root = insert(root, (i * 37) % 101);
    walk(root);
    unsigned char code[64];
    for (int i = 0; i < 64; i++) code[i] = (unsigned char)(i * 7 + argc);
    printf("%d %ld\n", machine(code, 64), collatz(argc + 26));
    int v = setjmp(back);
    if (v) return v;
    return guarded(argc) + classify(argv[0][0]) + (int)strlen(argv[0]);
}
