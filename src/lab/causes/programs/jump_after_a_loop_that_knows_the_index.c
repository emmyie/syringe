// One variable chooses what a loop does in each round and, after the loop, where the function goes through a jump
// table. gcc -O3 makes one loop for each value and jumps from the end of some of them to the table jump, without a
// new range check: on those ways the value is known from the "equal to" test in front of the loop. The other way in
// does check it. The decompiler forgets the test across the loop, takes all eight values of the mask, and reads one
// entry past the seven of the table.
#include <stdio.h>
unsigned short gate;
int box[8];
__attribute__((noinline)) void put(int v) { box[v & 7] += v; }
__attribute__((noinline)) int route(unsigned n, unsigned word) {
    unsigned kind = word & 7;
    int acc = 0;
    for (unsigned i = 0; i < n; i++) {
        switch (kind) {
        case 0: acc += i; break;
        case 1: gate &= 0x35; break;
        case 2: put(i); break;
        case 3: acc ^= i * 5; break;
        case 4: put(acc); break;
        case 5: acc -= gate; break;
        case 6: gate++; break;
        default: acc += 2; break;
        }
    }
    switch (kind) {
    case 0: return acc + 11;
    case 1: return acc * 3;
    case 2: return box[acc & 7];
    case 3: return acc - gate;
    case 4: return box[n & 7] + 4;
    case 5: return acc ^ 99;
    case 6: return gate * 7;
    }
    return acc;
}
int main(void) { for (int i = 0; i < 64; i++) printf("%d ", route(i % 5, i)); printf("%d\n", gate); return 0; }
