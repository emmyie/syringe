// table[i - 2]: the number in the code is where a one-element object begins. An 8-byte object indexed in steps
// of 8 cannot be the array.
#include <stdio.h>
__attribute__((aligned(16))) long tiny = 7;
__attribute__((aligned(16))) long table[16] = {1};
__attribute__((noinline)) long two_back(unsigned long i) { return table[i - 2]; }
int main(void) {
    for (int i = 0; i < 16; i++) table[i] = i + 1;
    printf("%ld %ld\n", two_back(5), tiny);
    return 0;
}
