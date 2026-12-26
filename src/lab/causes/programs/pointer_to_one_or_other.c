/* A pointer that leads to one of two neighbours is compared with each of them. One begins where the other ends, so its
   address could also mean the end of the other; but the pointer can really lead there. */
extern int printf(const char *, ...);

char first[16] __attribute__((aligned(16)));
char second[16] __attribute__((aligned(16)));

__attribute__((noinline)) int kept(const char *text, int n)
{
    char *to = first;
    for (int i = 0; i < n; i++) {
        *to += 1;
        if (text[i] == 'x')
            to = second;
        else if (text[i] == 'y')
            to = first;
    }
    return to != second;
}

__attribute__((noinline)) int moved(const char *text, int n)
{
    char *to = second;
    for (int i = 0; i < n; i++) {
        *to += 1;
        if (text[i] == 'x')
            to = first;
        else if (text[i] == 'y')
            to = second;
    }
    return to != first;
}

int main(void)
{
    printf("%d %d %d %d\n", kept("abc", 3), kept("axc", 3), kept("axy", 3), kept("", 0));
    printf("%d %d %d %d\n", moved("abc", 3), moved("axc", 3), moved("axy", 3), moved("", 0));
    printf("%d %d\n", first[0], second[0]);
    return 0;
}
