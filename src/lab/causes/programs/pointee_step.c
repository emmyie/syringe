// A step of the value behind a pointer must not be printed as a step of the pointer: (*p)-- and *p-- differ.
#include <stdio.h>
__attribute__((noinline)) void take_one(int *spot) { (*spot)--; }
__attribute__((noinline)) void add_one(int *spot) { (*spot)++; }
int main(void) { int low = 5, high = 5; take_one(&low); add_one(&high); printf("%d %d\n", low, high); return 0; }
