/* The same results must come out natively, as ARM64 and as a Windows program.
 * Only fixed-width types: `long` has 4 bytes on Windows and 8 on Linux. */
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

struct pair { uint32_t key; uint32_t order; };

static int compare(const void *a, const void *b) {
    const struct pair *x = a, *y = b;
    if (x->key != y->key)
        return x->key < y->key ? -1 : 1;
    return x->order < y->order ? -1 : x->order > y->order;
}

static uint64_t mix(uint64_t h, uint64_t v) {
    return (h ^ v) * UINT64_C(0x100000001b3);
}

int main(void) {
    struct pair p[1000];
    uint32_t seed = 12345;
    for (uint32_t i = 0; i < 1000; i++) {
        seed = seed * 1103515245u + 12345u;
        p[i].key = (seed >> 16) % 97;
        p[i].order = i;
    }
    qsort(p, 1000, sizeof p[0], compare);
    uint64_t h = UINT64_C(0xcbf29ce484222325);
    for (int i = 0; i < 1000; i++)
        h = mix(mix(h, p[i].key), p[i].order);
    double sum = 0.0;
    for (int i = 1; i <= 1000; i++)
        sum += 1.0 / (double)(i * i);
    char text[64];
    snprintf(text, sizeof text, "%.12f", sum);
    printf("hash=%" PRIu64 "\n", h);
    printf("sum=%s len=%d\n", text, (int)strlen(text));
    printf("signed=%" PRId64 " pointer=%d\n", (int64_t)INT32_MIN - 1, (int)sizeof(void *));
    return 0;
}
