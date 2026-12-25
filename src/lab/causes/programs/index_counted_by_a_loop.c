// A loop over the four elements of the first of two tables that lie one behind the other. The count bounds the
// index: nothing has to be warned about.
#include <stdio.h>
volatile unsigned second[4] = {5, 6, 7, 8};
volatile unsigned first[4] = {1, 2, 3, 4};
__attribute__((noinline)) unsigned total(unsigned s) { for (long i = 0; i < 4; i++) s = s * 3 + first[i]; return s + second[s & 3]; }
int main(void) { printf("%u\n", total(1)); return 0; }
