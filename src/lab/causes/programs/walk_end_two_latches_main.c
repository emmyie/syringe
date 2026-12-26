#include <stdio.h>
extern long shelf[16];
extern signed char tiles[16];
static int history;
void report(int v) { history = history * 3 + v; }
int stride(int);
int main(void) {
    int a = stride(5);
    int b = stride(6);
    printf("%d %d %d %d %ld\n", a, b, history, tiles[0], shelf[0]);
    return 0;
}
