#include <stdio.h>
struct item { int pad; int kind; };
long route(const struct item *item, long noted);
long stored(int kind, int **where);
long narrow(const struct item *item, long noted);
int main(void) {
    int target = 0;
    int *to = &target;
    for (int i = 0; i < 5; i++) {
        struct item item = {0, i};
        printf("%ld %ld %ld ", route(&item, i), stored(i, &to), narrow(&item, i));
    }
    printf("%d\n", target);
    return 0;
}
