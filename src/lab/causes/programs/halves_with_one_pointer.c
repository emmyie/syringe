// The two halves of an array are walked at once, one from each end. The compiler keeps the pointer that walks up and
// computes the other element from it: 2 * (the array + n) - p - 2 bytes. The number of the array stands in the
// address twice, and C that prints it as a number is right only where the data has not moved.
#include <stdint.h>
#include <stdio.h>
uint16_t half[64];
static inline uint64_t mirrored(const uint16_t *a, int n) {
    uint64_t s = 0;
    for (int i = 0; i < n / 2; i++) s += (uint64_t)a[i] ^ (uint64_t)a[n - 1 - i];
    return s;
}
__attribute__((noinline)) uint64_t halves(unsigned n) { return mirrored(half, n % 65); }
int main(void) {
    for (int i = 0; i < 64; i++) half[i] = i * 7 + 1;
    printf("%lu %lu %lu\n", halves(61), halves(8), halves(1));
    return 0;
}
