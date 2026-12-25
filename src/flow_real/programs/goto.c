/* An interpreter that jumps straight from one instruction's code to the next: the places it goes to stand in a table
 * of the data, and the function takes no address of them itself. */
#include <stdio.h>

struct step { const void *to; long arg; };

__attribute__((noinline, noclone)) long run(const struct step *volatile *out, long acc, const struct step *at) {
    static const struct step program[] = {
        { &&add, 5 }, { &&twice, 0 }, { &&add, -3 }, { &&done, 0 },
    };
    if (out) { *out = program; return 0; }
    goto *at->to;
add:
    acc += at->arg;
    at++;
    goto *at->to;
twice:
    acc *= 2;
    at++;
    goto *at->to;
done:
    return acc;
}

int main(int argc, char **argv) {
    const struct step *volatile program;
    run(&program, 0, 0);
    printf("%ld\n", run(0, argc, program));
    return 0;
}
