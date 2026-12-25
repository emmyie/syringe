#include <stdio.h>
#include <stdlib.h>

/* What is not expected to happen is put apart by the compiler, in a piece that works on the same stack. */
__attribute__((noinline, cold)) static void note(const char *why, int at) { fprintf(stderr, "%d %s\n", at, why); }

__attribute__((noinline)) int work(char **v, int n) {
    int sum = 0;
    for (int i = 0; i < n; i++) {
        if (v[i][0] == '!') {
            note(v[i], i);
            note(v[i], sum);
            abort();
        }
        sum += v[i][0];
        puts(v[i]);
    }
    return sum;
}

int main(int argc, char **argv) {
    printf("%d\n", work(argv, argc));
    return 0;
}
