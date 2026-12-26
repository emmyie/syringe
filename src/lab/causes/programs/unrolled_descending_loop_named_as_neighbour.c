// The descending loop comes out unrolled, and its steps read list[n - 1 - k] as *(list - 8k - 8 + 8n): bases in front of
// list, which lie in before. The C takes them for before + 128 - 8k and reads all of list through before, with no warning.
#include <stdio.h>
#include <stdint.h>
uint64_t before[16];
uint64_t list[16];

static uint64_t down(const uint64_t *a, int n) {
    uint64_t s = 0;
    for (int i = n - 1; i >= 0; i--)
        s = s * 3 + a[i];
    return s;
}

__attribute__((noinline)) uint64_t f(uint32_t p) {
    return down(list, p % 17);
}

int main(void) {
    for (int i = 0; i < 16; i++)
        list[i] = i + 1, before[i] = 1000 + i;
    printf("%lu %lu %lu\n", f(5), f(16), before[0]);
    return 0;
}
