// See halves_with_one_pointer_32.s.
#include <stdint.h>
#include <stdio.h>
uint32_t first32[64];
uint64_t halves32(uint32_t n);
int main(void) {
    for (int i = 0; i < 64; i++) first32[i] = i * 13 + 1;
    printf("%lu %lu %lu\n", halves32(61), halves32(8), halves32(1));
    return 0;
}
