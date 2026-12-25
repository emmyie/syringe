/* error_at_line() comes back for a line reported a second time while error_one_per_line is set, whatever the status
 * is. */
#include <error.h>
#include <stdio.h>
#include <stdlib.h>
extern int error_one_per_line;

__attribute__((noinline)) int report(int status, int v) {
    error_at_line(1, 0, "x.c", 7, "value %d", v);
    puts("after");
    return v + status;
}

int main(int argc, char **argv) {
    error_one_per_line = 1;
    error_at_line(0, 0, "x.c", 7, "first");
    printf("%d\n", report(0, argc + 41));
    return 0;
}
