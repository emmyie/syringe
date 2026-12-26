// A walk down through an array of pairs, by a pointer that comes from outside, ends a whole pair in front of the
// array. That number lies in the array before, and only the step of the walk says that it is meant from behind.
#include <stdio.h>
struct pair { long x, y; };
struct pair a[2] = {{1, 2}, {3, 4}};
struct pair b[2] = {{5, 6}, {7, 8}};
__attribute__((noinline)) long down(struct pair *p) {
    long s = 0;
    for (; p != b - 1; p--) s = s * 3 + p->x + p->y;
    return s;
}
struct pair *volatile last = b + 1;
int main(void) { printf("%ld %ld\n", down(last), a[0].x); return 0; }
