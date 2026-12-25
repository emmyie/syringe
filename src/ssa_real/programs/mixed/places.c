// Functions that agree about arguments on the stack. mixed.py replaces one of them after the other.

long sink = 77;

//- writes7: its last argument is only written.
long writes7(long a, long b, long c, long d, long e, long f, long g) { g = sink; sink += g; return a + b + c + d + e + f; }

//- calls7
long writes7(long, long, long, long, long, long, long);
long calls7(long x) { long keep = x * 1000003; long r = writes7(x, x + 1, x + 2, x + 3, x + 4, x + 5, 0); return r + keep; }

//- writes9: only the last of the three on the stack is touched.
int writes9(int a, int b, int c, int d, int e, int f, int g, int h, char i) { i = (char)sink; sink += i; return a - b + c - d + e - f; }

//- calls9
int writes9(int, int, int, int, int, int, int, int, char);
int calls9(int x) { int keep = x * 77; int more = x ^ 5; int r = writes9(x, 2, 3, x, 5, 6, 7, x, 9); return r + keep * more; }

//- unused8: nothing is touched.
long unused8(long a, long b, long c, long d, long e, long f, long g, long h) { return a; }

//- calls8
long unused8(long, long, long, long, long, long, long, long);
long calls8(long x) { long keep = x * 3; return unused8(x, 1, 2, 3, 4, 5, x + 6, 7) + keep; }

//- reuses7: the place for the argument is a variable like any other.
long reuses7(long a, long b, long c, long d, long e, long f, int g) { for (g = g & 15; g > 0; g--) a = a * b + sink; return a ^ c ^ d ^ e ^ f; }

//- calls_reuses7
long reuses7(long, long, long, long, long, long, int);
long calls_reuses7(long x) { long keep = x - 9; return reuses7(x, 3, 4, 5, 6, 7, (int)x + 2) + keep; }

//- main
int printf(const char *, ...);
long calls7(long); int calls9(int); long calls8(long); long calls_reuses7(long);
int main(void) {
    for (int i = 1; i < 5; i++) printf("%ld %d %ld %ld %ld\n", calls7(i), calls9(i), calls8(i), calls_reuses7(i), sink);
    return 0;
}
