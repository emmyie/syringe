// Functions that only call themselves or each other. If nobody else does, whoever begins with them is not seen, and what
// they do with their own results says nothing about how wide these are. If somebody is seen who calls them, that one says it.
#include <stdint.h>
#include <stdio.h>
#define N __attribute__((noinline))
N uint64_t alone(uint32_t n) { return n < 2 ? n + 0x100000001u * 3ull : alone(n - 1) * 3 + alone(n - 2); }
N uint64_t even(uint64_t n);
N uint64_t odd(uint64_t n) { return n == 0 ? 1ull << 40 : even(n - 1) * 5 + 1; }
N uint64_t even(uint64_t n) { return n == 0 ? 1ull << 35 : odd(n - 1) * 3 + 2; }
N uint64_t again(uint64_t n, uint64_t a) { return n == 0 ? a : again(n - 1, a * 0x100000001ull + n); }
N __attribute__((noipa)) uint64_t begins(uint64_t n) { return n == 0 ? 1ull << 50 : begins(n - 1) * 7 + n; }
volatile int calls;
N uint64_t hands_on(uint64_t n) { uint64_t r = begins(n + 1); calls++; return r; }
N uint64_t known(uint32_t n) { return n < 2 ? n + 7ull : known(n - 1) * 3 + known(n - 2); }
N uint64_t left(uint64_t n);
N uint64_t right(uint64_t n) { return n == 0 ? 11 : left(n - 1) * 5 + 1; }
N uint64_t left(uint64_t n) { return n == 0 ? 13 : right(n - 1) * 3 + 2; }

// These lie far behind the functions, so that no address of them is anywhere in the program.
#define FAR(f) static char *volatile far_##f = (char *)f + 0x1000000
FAR(alone);
FAR(odd);
FAR(again);
FAR(hands_on);
volatile long distance = 0x1000000;
#define CALL(f, type) ((uint64_t (*) type)(far_##f - distance))

int main(void) {
    for (uint64_t n = 0; n < 9; n += 2) {
        printf("%llx %llx ", (unsigned long long)CALL(alone, (uint32_t))(n), (unsigned long long)CALL(odd, (uint64_t))(n));
        printf("%llx %llx ", (unsigned long long)CALL(again, (uint64_t, uint64_t))(n, n + 5), (unsigned long long)CALL(hands_on, (uint64_t))(n));
        printf("%x %x\n", (unsigned)known(n), (unsigned)right(n));
    }
    return 0;
}
