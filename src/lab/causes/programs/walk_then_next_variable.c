// A loop over an array that clang counts from -32 up to 0: the instruction holds the address behind the array,
// which is where the next variable begins. Without symbols that variable is written as an element behind the
// array, so the C is right only while the two stay where they were.
#include <stdio.h>
short wheel[16];
unsigned char total;

__attribute__((noinline)) int stir(const short *pattern, int limit) {
    int sum = 0;
    for (int i = 0; i < 16; i++) {
        wheel[i] ^= (pattern[0] > limit);
        sum += wheel[i];
    }
    total = sum;
    return sum;
}

int main(void) {
    short seven = 7;
    for (int i = 0; i < 16; i++) wheel[i] = i;
    int a = stir(&seven, 3);
    int b = stir(&wheel[5], 2);
    printf("%d %d %d %d\n", a, b, total, wheel[0]);
    return 0;
}
