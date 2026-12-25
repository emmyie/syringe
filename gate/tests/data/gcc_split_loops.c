/* GCC 14.2.1 gets this wrong at -O3: "Loop split." (-fsplit-loops) on the comparison i <= 9 makes the do-while
   run ten times when end is 0, where it runs once. Clang and its sanitizers see nothing wrong with it. Cut down
   from a generated program. Test data: do not edit. */
#include <stdint.h>
#include <stdio.h>

uint32_t g3;
int16_t g6[16];
int calls;

__attribute__((noipa)) void poke(void *p)
{
    (void)p;
    calls++;
}

__attribute__((noipa)) void run(uint8_t p0, int16_t *q0, unsigned end)
{
    uint32_t v2 = (uint32_t)q0[p0 & 15u];
    uint32_t i = 0;
    do {
        switch ((uint32_t)p0 & 7u) {
        case 1u:
            if ((uint32_t)(int64_t)g3 & 16u) {
            } else {
                poke(q0);
            }
            g6[p0 & 15u] = (int16_t)((uint32_t)(int16_t)((uint32_t)(int16_t)((int16_t)32744 % (int16_t)-125)
                                     << ((uint32_t)(int16_t)(i <= 9U) & 15u))
                                     * (uint32_t)(int16_t)((13 >> (v2 & 31u)) == (int32_t)p0));
        }
    } while (++i < end);
}

int main(void)
{
    int16_t q[16] = {0};
    for (unsigned end = 0; end < 16; end++) {
        calls = 0;
        run(1, q, end);
        if (calls != (int)(end ? end : 1))
            printf("end=%u: %d iterations\n", end, calls);
    }
    puts("done");
}
