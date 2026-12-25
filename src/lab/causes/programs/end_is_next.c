// A loop stops at the end of head[], which is also the start of tail[]. It is right only while tail[] lies
// behind head[].
#include <stdio.h>
long head[8], tail[8];
__attribute__((noinline)) void note_down(void *where) { *(char *)where = 1; }
__attribute__((noinline)) long add_all(int k) {
    char pad[24] = {0};
    note_down(&pad[k & 7]);
    long s = pad[k & 7];
    for (long *p = head; p != head + 8; ++p) s += *p;
    return s + tail[k & 7];
}
int main(void) {
    for (int i = 0; i < 8; i++) { head[i] = i + 1; tail[i] = 100; }
    printf("%ld\n", add_all(2));
    return 0;
}
