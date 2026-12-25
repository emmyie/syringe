/* One of each way to refer to something. */
int counter;
volatile int limit = 7;

__attribute__((noinline)) int helper(int x) { return x + 1; }
int (*const hooks[])(int) = { helper };

__attribute__((noinline)) void poke(int v) { counter = v; }
__attribute__((noinline)) int peek(void) { return limit; }
__attribute__((noinline)) int *give(void) { return &counter; }

int main(int argc, char **argv) {
    poke(argc);
    int r = helper(peek()) + *give();
    return r + hooks[argc > 5 ? 0 : argc - 1](r);
}
