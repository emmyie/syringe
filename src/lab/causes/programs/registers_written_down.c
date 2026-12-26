/* A function writes registers that belong to its caller into a structure and hands over its address, as a function that
   reports a crash does. That looks just like a place where a register is kept to be given back. No C can say what is in
   them, so it has to be said that they are read. */
#include <stdio.h>
struct state { long number; long rbx, r12, r13; };
struct state last;

__attribute__((noinline)) long note(struct state *s) {
    last = *s;
    return s->number * 2;
}

__attribute__((noinline)) long report(long number) {
    struct state s;
    s.number = number;
    __asm__ volatile("movq %%rbx, %0\n\tmovq %%r12, %1\n\tmovq %%r13, %2" : "=m"(s.rbx), "=m"(s.r12), "=m"(s.r13));
    return note(&s) + 1;
}

int main(void) {
    long a = report(4);
    printf("%ld %ld\n", a, last.number);
    return 0;
}
