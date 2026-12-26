#include <stdio.h>
void touch(int *p) { if (p) p[0]++; }
int choose(int);
int main(void) {
    for (int k = 0; k < 12; k++) printf("%d ", choose(k));
    puts("");
    return 0;
}
