// second_row[] ends where first_row[] begins. An index masked with 7 waits in a stack slot over a call that gets
// the address of another local. It cannot reach back into second_row[], so nothing has to be warned about.
#include <stdio.h>
long second_row[8], first_row[8];
__attribute__((noinline)) void poke(long *p) { p[0]++; }
__attribute__((noinline)) long walk(unsigned n) {
    long local[2] = {1, 2};
    long sum = first_row[n & 1];
    unsigned long k = n & 7;
    poke(local);
    return sum + first_row[k] + local[0];
}
int main(void) {
    for (int i = 0; i < 8; i++) first_row[i] = i;
    printf("%ld %ld\n", walk(3), second_row[0]);
    return 0;
}
