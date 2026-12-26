// Swapping text[i] with text[n - 1 - i], the compiler computes n - 1 - i as (text - 1 + n) - (text + i). The C knows
// text in the second and keeps the first as the number 4210751: in any other program it reads and writes elsewhere.
#include <stdio.h>
#include <stdint.h>
int8_t text[32];

__attribute__((noinline)) void turn(uint32_t n) {
    for (uint32_t i = 0; i < n / 2; i++) {
        int8_t x = text[i];
        text[i] = text[n - 1 - i];
        text[n - 1 - i] = x;
    }
}

int main(int argc, char **argv) {
    for (int i = 0; i < 32; i++)
        text[i] = i + argc;
    turn(9 + argc);
    printf("%d %d %d\n", text[0], text[4], text[9]);
    return 0;
}
