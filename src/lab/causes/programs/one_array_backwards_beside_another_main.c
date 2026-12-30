// See one_array_backwards_beside_another.s.
#include <stdint.h>
#include <stdio.h>
uint32_t first32[64];
uint32_t second32[64];
uint64_t mirrored(uint32_t n);
int main(void) {
    for (int i = 0; i < 64; i++) { first32[i] = i * 13 + 1; second32[i] = i * 7 + 2; }
    printf("%lu %lu %lu\n", mirrored(61), mirrored(8), mirrored(1));
    return 0;
}
