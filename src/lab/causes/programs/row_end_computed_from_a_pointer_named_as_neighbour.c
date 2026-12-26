// The loop over rows ends at q + 448, one row and more behind q, and the compiler computes that end from the
// register that holds q + 112 (lea 336(rsi)). The C makes one constant of it and names what lies there: &m[96].
// No warning. With the two variables apart the loop does not end.
#include <stdio.h>
#include <stdint.h>
uint64_t q[3][7][2];
uint64_t m[5][7];

__attribute__((noinline)) uint64_t total(void) {
    uint64_t h = 0;
    for (int i = 0; i < 3; i++)
        for (int j = 0; j < 7; j++)
            h = h * 31 + q[i][j][0] + q[i][j][1] * 3;
    return h;
}

int main(void) {
    for (int i = 0; i < 3; i++)
        for (int j = 0; j < 7; j++)
            q[i][j][0] = i * 10 + j, q[i][j][1] = i + j;
    m[0][0] = 1;
    printf("%lu %lu\n", total(), m[0][0]);
    return 0;
}
