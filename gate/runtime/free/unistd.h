/* Only what the test programs use. See libc.c. */
#include <stddef.h>
typedef long ssize_t;
ssize_t write(int, const void *, size_t);
_Noreturn void _exit(int);
