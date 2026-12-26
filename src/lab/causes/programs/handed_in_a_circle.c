/* Two functions that call each other and leave the registers of the other arguments as they came. Neither takes more
 * than one: only from each other could they have heard of more. */
#include <stdio.h>

int steps;

__attribute__((noinline)) int is_odd(unsigned n);

__attribute__((noinline)) int is_even(unsigned n)
{
    if (n == 0)
        return 1;
    int r = is_odd(n - 1);
    steps++;
    return r;
}

__attribute__((noinline)) int is_odd(unsigned n)
{
    if (n == 0)
        return 0;
    int r = is_even(n - 1);
    steps += 2;
    return r;
}

int main(void)
{
    for (unsigned n = 0; n < 9; n++) {
        int r = is_even(n);
        printf("%u %d %d\n", n, r, steps);
    }
    return 0;
}
