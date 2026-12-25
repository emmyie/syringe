// Without symbols, the address of a global is handed to a function of the program that reads through it. That it
// reads shows the number is an address.
#include <stdio.h>
int cells[8] = {1, 2, 3, 4, 5, 6, 7, 8};
__attribute__((noinline)) int peek(const int *p) { return *p + 1; }
__attribute__((noinline)) int run(int x) { return peek(&cells[5]) + x; }
int main(void) { printf("%d\n", run(2)); return 0; }
