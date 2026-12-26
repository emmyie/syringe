#include <stdio.h>
short choose(int which, int key);
int main(void) {
    printf("%d %d %d %d\n", choose(0, 70000), choose(1, 3), choose(2, 70000), choose(3, 1));
    return 0;
}
