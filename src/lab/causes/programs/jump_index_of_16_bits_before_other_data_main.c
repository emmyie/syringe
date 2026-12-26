#include <stdio.h>
void stamp(char *spot) { *spot = 1; }
long pick(long unused, long way);
int main(void) {
    for (int i = 0; i < 20; i++) printf("%ld ", pick(0, i));
    printf("\n");
    return 0;
}
