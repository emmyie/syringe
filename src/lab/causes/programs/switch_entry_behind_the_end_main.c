#include <stdio.h>
long choose(unsigned which, long a);
long after_choose(void);
int main(void) {
    for (unsigned i = 0; i < 12; i++) printf("%ld ", choose(i, (long)i * 5 - 9));
    printf("%ld\n", after_choose());
    return 0;
}
