#include <stdio.h>
long route(int flags);
int main(void) { for (int i = 0; i < 16; i++) printf("%ld ", route(i)); puts(""); return 0; }
