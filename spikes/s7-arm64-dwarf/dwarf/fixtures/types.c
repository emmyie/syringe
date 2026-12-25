/* C with its own corners: variable-length arrays, function pointers, qualifiers, nested blocks. */
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>

typedef struct node { struct node *next; const char *volatile name; uint32_t weights[3][2]; } node_t;
struct packet { uint8_t kind; union { uint64_t wide; struct { uint32_t lo, hi; } half; }; } __attribute__((packed));
enum state { IDLE, BUSY = 5, DONE };
static node_t pool[4];
int (*handler)(const node_t *restrict, ...);

static int count(const node_t *restrict n, ...) {
    va_list ap;
    va_start(ap, n);
    int total = va_arg(ap, int);
    va_end(ap);
    for (; n; n = n->next) {
        int weight = (int)n->weights[2][1];
        total += weight ? weight : 1;
    }
    return total;
}

static uint64_t fill(int n) {
    char buffer[n + 1];
    memset(buffer, 'x', (size_t)n);
    buffer[n] = 0;
    uint64_t h = 1469598103934665603u;
    for (int i = 0; i < n; i++) { uint8_t byte = (uint8_t)buffer[i]; h = (h ^ byte) * 1099511628211u; }
    return h;
}

int main(int argc, char **argv) {
    for (int i = 0; i < 3; i++) pool[i].next = &pool[i + 1], pool[i].weights[2][1] = (uint32_t)(argc * i);
    enum state st = argc > 1 ? BUSY : IDLE;
    struct packet p = {0};
    handler = count;
    p.kind = (uint8_t)st;
    p.wide = fill(argc + 16);
    {
        double ratio = (double)p.half.lo / (double)(p.half.hi | 1u);
        printf("%d %g %s\n", handler(pool, 10), ratio, argv[0]);
    }
    return st == DONE;
}
