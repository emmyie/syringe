// The first character of a text is read by itself, and the whole text is given to strlen. Without symbols the C declares
// data_X as one int8_t and passes &data_X: GCC knows that a text in an object of one byte has length 0. No warning.
#include <stdio.h>
#include <string.h>
char word[8] = "hello";

__attribute__((noinline)) unsigned long f(void) {
    char first = word[0];
    return first * 100 + strlen(word);
}

int main(void) {
    printf("%lu\n", f());
    return 0;
}
