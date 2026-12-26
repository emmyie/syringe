// A constant array read with an index that no mask and no single comparison limits, in a stripped program: nothing
// says where the array ends. The copy that the engine writes goes on into the jump table of the next function, and
// the case labels in it are written as functions that nobody has.
#include <stdio.h>
const signed char gait[32] = {3, -1, 4, 1, -5, 9, 2, -6, 5, 3, -5, 8, 9, 7, -9, 3, 2, 3, 8, 4, 6, 2, 6, 4, 3, 3, 8, 3, 2, 7, 9, 5};
int posts[32];
long route(long sought);

__attribute__((noinline)) long look(long sought) {
    long i = 0;
    while (posts[i] != sought)
        i++;
    return gait[i];
}

int main(void) {
    for (int i = 0; i < 32; i++) posts[i] = i;
    printf("%ld %ld %ld\n", look(7), look(20), route(3));
    return 0;
}
