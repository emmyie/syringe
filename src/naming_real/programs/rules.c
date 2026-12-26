// One function for each rule of the names, and one beside it for which the rule must not hold.
#include <assert.h>
#include <dirent.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <unistd.h>

#define KEEP __attribute__((noinline))

// Comes last of all, so it has no name yet when the function that gives back its address is met.
int comes_last(void);

struct box { long a, b, c, d; };

// Numbers in the data: a flag, a counter, and three that are neither.
static int verbose;
static long hits;
static int level;
// Among the initialised data, away from the others.
static int handed_out = 3;
static int from_argument;
// Among the initialised data too: its address is given out below.
long kept_value = 5;
// Looks like a flag, but its address is given out. Far from the others.
static __attribute__((aligned(256))) int lent = 1;

KEEP void flag_on(void) { verbose = 1; }
KEEP void flag_off(void) { verbose = 0; }
KEEP int flag_read(void) { return verbose ? 12 : 34; }
KEEP void count_hit(void) { hits++; }
KEEP long count_read(void) { return hits * 3; }
KEEP void level_two(void) { level = 2; }
KEEP void level_none(void) { level = 0; }
KEEP void level_seven(void) { level = 7; }
KEEP int level_read(void) { return level * 5; }
KEEP void touch(int *p) { *p += getchar(); }
KEEP void hand_out(void) { touch(&handed_out); }
KEEP void hand_out_set(void) { handed_out = 1; }
KEEP void lend(void) { touch(&lent); }
KEEP void lent_clear(void) { lent = 0; }
KEEP int lent_read(void) { return lent + 11; }
KEEP int hand_out_read(void) { return handed_out + 7; }
KEEP void argument_set(int v) { from_argument = v; }
KEEP int argument_read(void) { return from_argument + 9; }

// Short functions.
KEEP void does_nothing(void) { __asm__ volatile(""); }
KEEP int gives_zero(void) { return 0; }
KEEP int gives_minus(void) { return -1; }
KEEP long gives_second(long a, long b) { (void)a; return b; }
KEEP long gives_sum(long a, long b) { return a + b; }
KEEP long field_get(struct box *p) { return p->c; }
KEEP long field_get_far(struct box *p, struct box *q) { (void)p; return q->c; }
KEEP void field_set(struct box *p, long v) { p->d = v; }
KEEP void field_clear(struct box *p) { p->b = 0; }
KEEP void field_two(struct box *p, long v) { p->a = v; p->b = v; }
KEEP long global_get(void) { return kept_value; }
KEEP void global_set(long v) { kept_value = v; }
KEEP void global_add(long v) { kept_value += v; }
KEEP int pass_on(const char *s) { return puts(s); }
KEEP int pass_changed(const char *s) { return puts(s + 1); }

// Texts.
KEEP void say_usage(void) { fputs("usage: tool [options] FILE\n", stderr); }
KEEP void open_fail(const char *p) { fprintf(stderr, "cannot open the settings file %s\n", p); }
KEEP void shared_one(void) { puts("a line that many share"); fflush(stdout); }
KEEP void shared_two(int n) { if (n) puts("a line that many share"); }
KEEP void shared_three(int n) { while (n--) puts("a line that many share"); }
KEEP void shared_four(int n) { if (n > 3) puts("a line that many share"); }
KEEP void many_texts(int n) {
    puts("first of the many lines");
    puts("second of the many lines");
    puts("third of the many lines");
    puts("fourth of the many lines");
    if (n) puts("fifth of the many lines");
}

// What a function gives back that lies in the program, and a function that only goes on to another of ours.
KEEP const char *fixed_answer(void) { return "a fixed answer"; }
KEEP long *where_kept(void) { return &kept_value; }
KEEP void *where_first(void) { return (void *)comes_last; }
KEEP void spin(void) { for (;;) __asm__ volatile(""); }

// The name of a source file that two functions share, one of a header, and a file that one function opens.
KEEP void note_at(const char *file, int line) { fprintf(stderr, "%s %d\n", file, line); }
KEEP void part_one(int n) { if (n) note_at("parts/engine.c", n); note_at("parts/engine.c", 1); }
KEEP void part_two(int n) { while (n--) note_at("parts/engine.c", n + 7); }
KEEP void header_one(int n) { note_at("parts/list.h", n); note_at("parts/list.h", 2); }
KEEP void header_two(int n) { note_at("parts/list.h", n + 1); note_at("parts/list.h", 3); }
KEEP void makes_file(void) { FILE *f = fopen("made/output.c", "w"); if (f) fclose(f); }

// Two texts of the same words, and a pointer that only says where one is.
KEEP void twice_one(void) { fputs("same words!", stdout); }
KEEP void twice_two(void) { fputs("same words?", stderr); }

// Ends the program at once, without and with a text; and pointers that may be changed.
KEEP void just_stop(void) { abort(); }
KEEP void die_broken(void) { puts("the store is broken"); abort(); }
long *places[2] = { &kept_value, &kept_value };
KEEP long read_place(int i) { return *places[i & 1]; }
KEEP void move_place(int i, long *p) { places[i & 1] = p; }

__attribute__((constructor)) static void at_start(void) { fflush(stderr); }
__attribute__((destructor)) static void at_end(void) { fflush(stdout); }

// Calls.
KEEP int makes_socket(void) { return socket(2, 1, 0) + 1; }
KEEP int lists_folder(const char *p) {
    DIR *d = opendir(p);
    int n = 0;
    while (d && readdir(d)) n++;
    if (d) closedir(d);
    return n;
}
KEEP void only_copies(char *d, const char *s) {
    size_t n = strlen(s);
    char *c = malloc(n + 1);
    memcpy(c, s, n + 1);
    strcpy(d, c);
    free(c);
}
KEEP void write_out(const void *p, size_t n) { if (fwrite(p, 1, n, stdout) != n) level = 0; }
KEEP void stop_hard(int n) { if (n) puts("x"); abort(); }
KEEP void stop_soft(int n) { fflush(stdout); exit(n + 1); }
KEEP void stop_never(void) { for (;;) pause(); }
KEEP void check_positive(int n) { assert(n > 0 && "positive"); }
KEEP int forward_socket(void) { return makes_socket(); }

// Pointers and tables in read-only data.
const char *const colours[] = { "red colour", "green colour", "blue colour" };
void (*const steps[])(void) = { flag_on, flag_off, count_hit };
const char *const banner = "welcome to the tool";

KEEP int comes_last(void) { return getppid() + 3; }

int main(int argc, char **argv) {
    struct box b = { 0 };
    char room[64];
    flag_on(); flag_off(); count_hit(); level_two(); level_none(); level_seven(); hand_out(); hand_out_set(); lend(); lent_clear();
    argument_set(argc); does_nothing();
    printf("%d %ld %d %d %d\n", flag_read(), count_read(), level_read(), hand_out_read(), argument_read());
    printf("%d %d %ld %ld %ld %ld\n", gives_zero(), gives_minus(), gives_second(1, argc), gives_sum(argc, 2),
        field_get(&b), field_get_far(&b, &b) + lent_read());
    field_set(&b, argc); field_clear(&b); field_two(&b, argc); global_set(argc); global_add(1);
    printf("%ld %d %d\n", global_get(), pass_on(argv[0]), pass_changed(argv[0]));
    say_usage(); open_fail(argv[0]); shared_one(); shared_two(argc); shared_three(argc); shared_four(argc);
    many_texts(argc);
    printf("%d %d %d\n", makes_socket(), lists_folder("."), forward_socket());
    printf("%s %p\n", fixed_answer(), (void *)where_kept());
    part_one(argc); part_two(argc); header_one(argc); header_two(argc); makes_file(); twice_one(); twice_two();
    printf("%d\n", ((int (*)(void))where_first())());
    if (argc == 8) spin();
    if (argc == 7) just_stop();
    if (argc == 6) die_broken();
    move_place(argc, &kept_value);
    printf("%ld\n", read_place(argc));
    only_copies(room, argv[0]); write_out(room, 3); check_positive(argc);
    puts(colours[argc % 3]);
    steps[argc % 3]();
    puts(*(const char *const volatile *)&banner);
    if (argc == 5) stop_hard(argc);
    if (argc == 6) stop_soft(argc);
    if (argc == 7) stop_never();
    return 0;
}
