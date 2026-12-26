/* A structure of two numbers comes back in two registers. A second function hands it on, a third takes it apart, and a
   fourth has nothing to say about the second part but uses the register. */
#include <stdio.h>
struct span { const char *start; long length; };
struct found { long at; int kind; };

__attribute__((noinline)) struct span word(const char *s) {
    while (*s == ' ') s++;
    long n = 0;
    while (s[n] && s[n] != ' ') n++;
    return (struct span){s, n};
}
__attribute__((noinline)) struct found look(const char *s, char c) {
    for (long i = 0; s[i]; i++)
        if (s[i] == c) return (struct found){i, c > 'm' ? 2 : 1};
    return (struct found){-1, 0};
}
__attribute__((noinline)) struct span after(const char *s) {
    struct span w = word(s);
    return word(w.start + w.length);
}
__attribute__((noinline)) long weight(const char *s) {
    struct span w = after(s);
    struct found f = look(w.start, 'r');
    return w.length * 100 + f.at * 10 + f.kind;
}
__attribute__((noinline)) long plain(long a, long b) { return a / b; }

int main(void) {
    struct span w = after("  two words here");
    printf("%.*s %ld %ld %ld\n", (int)w.length, w.start, w.length, weight("two words here"), plain(17, 5));
    return 0;
}
