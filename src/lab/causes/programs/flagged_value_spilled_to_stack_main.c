#include <stdio.h>
long newest;
long look(long n, long limit);
void touch(long *p) { p[0] = 1; }
int main(void) {
    newest = 9;
    look(0, 3); printf("%ld ", newest);
    look(40, 100); printf("%ld ", newest);
    look(40, 3); printf("%ld\n", newest);
    return 0;
}
