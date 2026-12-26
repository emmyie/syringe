// A remainder of 11, then a switch over 9 of its values. The compiler checks the bound in the low 32 bits (cmp $8,
// %ecx) and jumps with the whole register, knowing the upper bits are zero. The decompiler knows the remainder is
// at most 10 but does not apply the 32-bit check to the 64-bit index, reads past the table and refuses.
#include <stdio.h>
unsigned tally, mix = 9;
__attribute__((noinline)) int sort_out(int code) {
    switch ((unsigned)((unsigned long)(long)code % 11)) {
    case 0: return tally * 3;
    case 1: return mix ^ 71;
    case 2: tally += 5; return 2;
    case 3: return tally - mix;
    case 4: return code >> 2;
    case 5: mix++; return code;
    case 6: return tally * tally;
    case 7: tally ^= code; return 1;
    case 8: return mix * 7;
    default: return -1;
    }
}
int main(void) {
    for (int i = -30; i < 30; i++) printf("%d ", sort_out(i));
    printf("%u %u\n", tally, mix);
    return 0;
}
