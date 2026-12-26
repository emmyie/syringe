// The same from C: both stores are moved out of the loop, each behind its own flag, and one of the two values is kept
// in rax. A way on which it was never set reads rax at the entry, which the engine takes for the count of a function
// with open arguments.
#include <stdio.h>
long newest, seen;
int board[64];

__attribute__((noinline)) long look(long n, long limit) {
    for (long i = 0; i < n; i++)
        if (board[i] > limit) {
            newest = board[i] * i;
        } else if (board[i] == 2) {
            seen = i;
        }
    return newest ^ seen;
}

int main(void) {
    for (int i = 0; i < 64; i++) board[i] = i * 7 % 31;
    newest = 5;
    long a = look(0, 3); printf("%ld %ld %ld\n", a, newest, seen);
    long b = look(40, 100); printf("%ld %ld %ld\n", b, newest, seen);
    long c = look(40, 3); printf("%ld %ld %ld\n", c, newest, seen);
    return 0;
}
