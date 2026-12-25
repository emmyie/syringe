// A loop swaps 16-byte items through vector registers and calls a callback. What is left in those registers at
// the call is not an argument, neither of the call nor of the function.
#include <stdio.h>
struct item { long key, value; };
__attribute__((noinline)) void sink_one(struct item *a, long n, int (*less)(struct item *, struct item *)) {
    for (long i = n - 1; i > 0 && less(&a[i], &a[i - 1]); i--) {
        struct item t = a[i]; a[i] = a[i - 1]; a[i - 1] = t;
    }
}
static int by_key(struct item *x, struct item *y) { return x->key < y->key; }
int main(void) {
    struct item a[4] = { {2, 0}, {3, 0}, {4, 0}, {1, 0} };
    sink_one(a, 4, by_key);
    printf("%ld %ld %ld %ld\n", a[0].key, a[1].key, a[2].key, a[3].key);
    return 0;
}
