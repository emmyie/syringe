// A local buffer filled and copied by a block instruction whose count is only known when the program runs.
#include <stdio.h>
#include <string.h>

__attribute__((noinline)) unsigned long gather(const char *from, unsigned long n) {
    char buffer[256];
    memset(buffer, 'a', sizeof buffer);
    memcpy(buffer, from, n & 255);
    unsigned long sum = 0;
    for (unsigned i = 0; i < sizeof buffer; i += 7) sum = sum * 31 + (unsigned char)buffer[i];
    return sum;
}

int main(void) {
    char text[300];
    for (int i = 0; i < 300; i++) text[i] = (char)(' ' + i % 90);
    for (unsigned long n = 0; n < 260; n += 13) printf("%lu ", gather(text, n));
    printf("\n");
    return 0;
}
