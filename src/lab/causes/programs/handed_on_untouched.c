/* A function that hands its own arguments on to one that nobody knows (a call through a pointer).
   Nothing in it touches them, so its code does not show that it takes any. */
#include <stdio.h>
long (*hook)(long, long);
__attribute__((noinline)) long run(long x, long y) { return hook(x, y) + 1; }
__attribute__((noinline)) long middle(long x, long y) { return run(x, y) * 2; }
__attribute__((noinline)) long second(long x, long y) { (void)x; return hook(7, y) - 1; }
long both(long x, long y) { return 10 * x + y; }
int main(void) {
    hook = both;
    printf("%ld %ld\n", middle(4, 5), second(1, 2));
    return 0;
}
