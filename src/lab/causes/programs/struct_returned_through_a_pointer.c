// gcc and clang, any level, with and without symbols, engine 23d64df. A call through a pointer to a function that
// returns a structure of more than 8 bytes: warned, and wrong (only rax is kept). Expected: 508. Part: ssa.
#include <stdint.h>
#include <stdio.h>
struct P { uint64_t x; uint64_t y; };
__attribute__((noinline)) struct P make(uint64_t a) { struct P r = { a, a + 3 }; return r; }
__attribute__((noinline)) uint64_t through(struct P (*f)(uint64_t)) { struct P s = f(5); return s.x * 100 + s.y; }
int main(void) { printf("%lu\n", through(make)); return 0; }
