#include <stdio.h>

int table[8] = {1, 2, 3, 4, 5, 6, 7, 8};

__attribute__((noinline)) int helper(int x) { return x + table[4]; }

int main(int argc, char **argv) {
    int sum = 0;
    for (int i = 0; i < argc; i++) sum += helper(argv[i][0]);
    printf("sum of the arguments: %d\n", sum);
    return sum == 0;
}
