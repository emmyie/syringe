// Without optimisation the address a switch jumps to goes through rax. The function returns 16 bits, so the cases
// set only ax and the bytes above are still that address. The C keeps them: it reads the jump table, which it can only
// declare, since the table holds addresses inside this function. The original does not promise anything about those
// bytes, so the answer need not read the table at all.
#include <stdio.h>
__attribute__((noinline)) unsigned short price(unsigned kind) {
    switch (kind) {
    case 0: return 12;
    case 1: return 30000;
    case 2: return 7;
    case 3: return 4;
    case 4: return 1;
    case 5: return 250;
    }
    return 999;
}
int main(void) {
    for (unsigned k = 0; k < 9; k++) printf("%u ", price(k));
    printf("\n");
    return 0;
}
