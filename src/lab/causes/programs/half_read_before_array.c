// The low byte of a 2-byte element is read at table[i - 1], with the index written as i + i. The number is below
// the array.
#include <stdio.h>
char mark = 1;
__attribute__((aligned(16))) short table[16] = {5};
__attribute__((noinline)) int low_byte_before(int n) {
    int s = 0;
    if (n > 0) s = (unsigned char)table[(n & 15) - 1];
    return s;
}
int main(void) {
    for (int i = 0; i < 16; i++) table[i] = i + 1;
    printf("%d %d\n", low_byte_before(3), mark);
    return 0;
}
