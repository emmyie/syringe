// The second file: its jump table lands behind the array of the first.
int tally;

__attribute__((noinline)) long route(long sought) {
    switch (sought) {
    case 0: tally += 5; return 11;
    case 1: tally ^= 9; return tally * 3;
    case 2: tally -= 2; return tally / 7;
    case 3: tally |= 64; return tally % 13;
    case 4: tally <<= 2; return tally + 1;
    case 5: tally *= 17; return -tally;
    case 6: tally = ~tally; return tally >> 3;
    default: return 0;
    }
}
