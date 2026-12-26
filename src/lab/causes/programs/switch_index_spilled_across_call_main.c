#include <stdio.h>
int ticks;
void tick(void) { ticks++; }
long choose(long which, long a);
int main(void) {
    for (int i = 0; i < 10; i++) printf("%ld ", choose(i % 3, i));
    printf("%d\n", ticks);
    return 0;
}
