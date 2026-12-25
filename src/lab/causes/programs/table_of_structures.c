/* Tables of structures without a name, in which only every second or fourth word is read, and nothing says how far the
   index goes. Hard, because such a table looks like a list of texts that ends after its first one: the word behind it is
   a number. The names of the tables stay in the assembler, so the program has none for them. */
extern int printf(const char *, ...);
#define APART __attribute__((noinline))

struct pair { const char *name; long number; };
struct option { const char *name; long kind; const char *help; long limit; };
struct code { long number; const char *name; };

static const struct pair pairs[] __asm__(".Lpairs") = {{"red", 11}, {"green", 22}, {"dark blue", 33}, {"yellow", 44}};
static const struct option options[] __asm__(".Loptions") = {{"verbose", 1, "says more", 5}, {"quiet", 2, "says less", 6}, {"all", 3, "takes all", 7}};
static const struct code codes[] __asm__(".Lcodes") = {{101, "one"}, {202, "two"}, {303, "three"}};

APART const char *second_word(unsigned long n) { return pairs[n].name; }
APART const char *fourth_word(unsigned n) { return options[n].name; }
APART const char *number_first(unsigned long n) { return codes[n].name; }
APART long number_of_pair(unsigned n) { return pairs[n].number; }

int main(void) {
    for (unsigned long n = 0; n < 4; n++) printf("%s %ld\n", second_word(n), number_of_pair(n));
    for (unsigned long n = 0; n < 3; n++) printf("%s %s\n", fourth_word(n), number_first(n));
    return 0;
}
