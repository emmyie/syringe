// The callee only writes its seventh argument, a stack slot that belongs to it.
extern long sink;
long tally(long a, long b, long c, long d, long e, long f, long g) {
    g = sink;                    /* the callee's own parameter: written, not read */
    sink += g;
    return a + b + c + d + e + f;
}
