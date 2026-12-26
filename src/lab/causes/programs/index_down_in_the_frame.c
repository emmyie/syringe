// The counter starts at 3, one past the end of wheel[3], and is taken down before it is used. It stays in the frame,
// because another local is given away. Who takes it that the index can be 3 gives wheel[i] the base of what follows
// wheel: after[i - 3]. Without the write of wheel[0], or without the call, the C is right.
#include <stdio.h>
unsigned long wheel[3];
unsigned long after;

__attribute__((noinline)) void hand_over(long *where) { *where = 5; }

__attribute__((noinline)) unsigned long stir(void) {
    long spare;
    hand_over(&spare);
    unsigned long total = spare;
    for (unsigned long i = 3; i != 0;) {
        i--;
        wheel[0] = 1;
        total += wheel[i];
    }
    return total;
}

int main(void) {
    wheel[1] = 2;
    after = 9;
    unsigned long a = stir();
    printf("%lu %lu\n", a, after);
    return 0;
}
