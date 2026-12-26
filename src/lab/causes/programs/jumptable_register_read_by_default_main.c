#include <stdio.h>
long choose(int, long);
int main(void) { for (int k = 0; k < 6; k++) printf("%ld ", choose(k, 100 + k)); puts(""); return 0; }
