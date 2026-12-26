/* Only what the test programs use. See libc.c. */
#include <stddef.h>
#define PROT_NONE 0
int mprotect(void *, size_t, int);
