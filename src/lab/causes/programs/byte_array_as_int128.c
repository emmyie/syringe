// A loop over a byte array becomes one 16-byte vector operation. Declaring the array as a 16-byte integer
// promises an alignment it need not have: a compiler may then add a small offset with OR.
#include <stdio.h>
unsigned char tags[16];
unsigned char *cursor;
__attribute__((noinline)) void mark(unsigned long i, unsigned char k) {
    for (int j = 0; j < 16; j++)
        tags[j] -= k;
    cursor = &tags[i & 7];
}
int main(void) {
    mark(5, 3);
    printf("offset %d\n", (int)(cursor - tags));
    return 0;
}
