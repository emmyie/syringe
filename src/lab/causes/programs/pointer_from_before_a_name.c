// Loops over arrays with names whose machine code begins with a pointer in front of the array, or adds an index to an
// address in front of it, while the array is also used by its name before and after. C compilers assume that no pointer
// comes from in front of an object, so in C such a pointer must not be one that they can follow to the name.
#include <stdio.h>
unsigned long numbers[16];
unsigned short halves[40];
__attribute__((noinline)) unsigned long counted_from_one(long n, unsigned long value) {
    unsigned long before = numbers[0];
    for (long i = 1; i <= n; i++) numbers[i - 1] = value + i;
    return before * 1000 + numbers[0];
}
__attribute__((noinline)) unsigned long downwards(long n, unsigned long value) {
    unsigned long before = numbers[1];
    for (long i = n; i > 0; i--) numbers[i - 1] += value * i;
    return before * 1000 + numbers[1];
}
__attribute__((noinline)) unsigned long behind_a_test(unsigned long which, unsigned short value) {
    unsigned long before = halves[2];
    if (which > 6 && which < 47) halves[which - 7] = value;
    return before * 1000 + halves[2];
}
__attribute__((noinline)) unsigned long moved(unsigned long *list, unsigned long value) {
    unsigned long before = numbers[0];
    list[1] = value;
    return before * 1000 + numbers[0];
}
int main(void) {
    for (int i = 0; i < 16; i++) numbers[i] = i + 3;
    for (int i = 0; i < 40; i++) halves[i] = i + 5;
    printf("%lu\n", counted_from_one(5, 20));
    printf("%lu\n", downwards(4, 7));
    printf("%lu\n", behind_a_test(9, 77));
    printf("%lu\n", moved(numbers, 9));
    return 0;
}
