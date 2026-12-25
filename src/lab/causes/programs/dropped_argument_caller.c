// A stack argument that the callee never reads still has to be part of the call: the callee writes into that
// slot of its caller's frame.
long tally(long, long, long, long, long, long, long);
__attribute__((noinline)) long collect(long x) {
    long keep = x * 1000003;
    long r = tally(x, x + 1, x + 2, x + 3, x + 4, x + 5, 0);
    return r + keep;
}
