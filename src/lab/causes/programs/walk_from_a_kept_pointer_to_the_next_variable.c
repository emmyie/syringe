// A walk starts where a variable of the program points and stops at the address behind an array, which is also the
// address of the next variable. Without symbols nothing says that an array ends there.
#include <stdio.h>
int wheel[4] = {1, 2, 3, 4};
int after[4] = {5, 6, 7, 8};
int *volatile cursor = wheel;
__attribute__((noinline)) long walk(void) {
    long s = 0;
    for (int *p = cursor; p != wheel + 4; p++) s += *p;
    return s;
}
int main(void) { printf("%ld %d\n", walk(), after[0]); return 0; }
