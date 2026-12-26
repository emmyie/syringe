#include <stdio.h>
int choose(int, int, int);
int main(void) {
    for (int k = 0; k < 12; k++) printf("%d ", choose(k, k, k));
    puts("");
    return 0;
}
