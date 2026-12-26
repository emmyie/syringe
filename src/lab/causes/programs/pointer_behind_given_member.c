// The function called is given the address of one member and changes the pointer that lies behind or before it. What
// the caller stored there no longer says where the walk goes, and the number that stops it is also where the array
// in front ends.
#include <stddef.h>
#include <stdio.h>
int first[4] = {1, 2, 3, 4};
int second[4] = {9, 10, 11, 12};
struct walk { long sum; int *at; long last; };
__attribute__((noinline)) void from_front(long *sum) { ((struct walk *)sum)->at = second; }
__attribute__((noinline)) void from_back(long *last) {
    ((struct walk *)((char *)last - offsetof(struct walk, last)))->at = second;
}
long by_front(void) {
    struct walk w = {0, first, 0};
    from_front(&w.sum);
    while (w.at != second + 4) w.sum += *w.at++;
    return w.sum;
}
long by_back(void) {
    struct walk w = {0, first, 0};
    from_back(&w.last);
    while (w.at != second + 4) w.sum += *w.at++;
    return w.sum;
}
int main(void) { printf("%ld %ld\n", by_front(), by_back()); return 0; }
