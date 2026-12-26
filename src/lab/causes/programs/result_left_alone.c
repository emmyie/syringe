/* On one way the function leaves without setting its result, which C allows as long as nobody looks at it. The register
   then holds what the caller had in it, and that is nothing that the function needs from its caller. */
#include <stdio.h>
__attribute__((noinline)) long triple(long *p) { if (p) return *p * 3; }
int main(void) {
    long x = 5;
    triple(0);
    printf("%ld\n", triple(&x));
    return 0;
}
