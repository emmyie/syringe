/* Calls one function with each of its two pointers put where an access outside what is claimed of it faults. Where
   neither address is said to be used as a number, the function is also called with the two buffers changing places,
   which must give the same result and leave the same bytes.

   One argument: a file with a case on each line: name n m length seed, then for a and for b: the sort and size of the
   reads, the sort and size of the writes, whether something may be accessed in front, and whether the address is used
   as a number. Sorts: 0 so many bytes, 1 a text, 2 anything. */
#define _GNU_SOURCE
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>

#define PAGE 4096L
#define GUARD (16 * PAGE)
#define DATA (16 * PAGE)

typedef long (*Under)(unsigned char *, unsigned char *, long, long);
struct Entry { const char *name; Under under; };
extern struct Entry table[];

/* back: the function may give the address back; the rest is what it does apart from that. */
struct Claim { int read_sort; long read; int write_sort; long write; int before; int counts; int back; };

static unsigned char *region[2];
static unsigned char *given[2];
/* The region that the buffer of each parameter lies in. */
static int slot[2] = {0, 1};

static void fault(int signal, siginfo_t *info, void *context) {
    unsigned char *at = info->si_addr;
    char line[96];
    (void)context;
    for (int i = 0; i < 2; i++) {
        if (region[i] && at >= region[i] && at < region[i] + 2 * GUARD + DATA) {
            int k = slot[0] == i ? 0 : 1;
            int n = snprintf(line, sizeof line, "param %d offset %ld\n", k, (long)(at - given[k]));
            if (write(1, line, n) < 0) _exit(4);
            _exit(3);
        }
    }
    _exit(5);
}

static unsigned long next(unsigned long *state) {
    *state = *state * 6364136223846793005UL + 1442695040888963407UL;
    return *state >> 33;
}

/* The buffer of parameter i for one way of looking: 0 the end, 1 where the writes end, 2 the front. */
static unsigned char *place(int i, int mode, struct Claim c, long length, unsigned long seed) {
    unsigned char *data = region[slot[i]] + GUARD;
    unsigned char *middle = data + DATA / 2;
    if (mprotect(data, DATA, PROT_READ | PROT_WRITE)) _exit(6);
    unsigned long state = seed + i;
    for (long k = 0; k < DATA; k++) data[k] = next(&state) % 8 == 0 ? 0 : next(&state);
    memset(data + DATA - 256, 0, 256);
    long read = c.read_sort == 1 ? length + 1 : c.read;
    long write = c.write_sort == 1 ? length + 1 : c.write;
    int unbounded = c.read_sort == 2 || c.write_sort == 2 || read > DATA / 4 || write > DATA / 4;
    long all = read > write ? read : write;
    unsigned char *p = middle;
    if (mode == 0 && !unbounded) p = data + DATA - all;
    if (mode == 1 && c.write_sort != 2 && write <= DATA / 4) p = middle - write;
    if (mode == 2 && !c.before) p = data;
    if (c.read_sort == 1 || c.write_sort == 1) {
        for (long k = 0; k < length && p + k < data + DATA; k++) p[k] = 1 + next(&state) % 255;
        if (p + length < data + DATA) p[length] = 0;
    }
    if (mode == 1 && c.write_sort != 2 && write <= DATA / 4) {
        if (mprotect(middle, DATA / 2, PROT_READ)) _exit(6);
    }
    return p;
}

static void call(Under under, int mode, long n, long m, long length, unsigned long seed, struct Claim *claim) {
    for (int i = 0; i < 2; i++) given[i] = place(i, mode, claim[i], length, seed);
    under(given[0], given[1], n, m);
    /* A text that is written keeps its end. */
    for (int i = 0; i < 2; i++)
        if (claim[i].write_sort == 1 && given[i][length] != 0) {
            printf("param %d end of text changed\n", i);
            fflush(stdout);
            _exit(3);
        }
    _exit(0);
}

/* What one call gives back and leaves in the two buffers, as one number. */
static unsigned long outcome(Under under, long n, long m, long length, unsigned long seed, struct Claim *claim) {
    for (int i = 0; i < 2; i++) given[i] = place(i, 0, claim[i], length, seed);
    unsigned long sum = under(given[0], given[1], n, m);
    /* An address that is said to come back is the same wherever it lies. */
    for (int i = 0; i < 2; i++)
        if (claim[i].back && sum == (unsigned long)given[i]) {
            sum = 0x9e3779b9 + i;
            break;
        }
    for (int i = 0; i < 2; i++) {
        const unsigned char *data = region[slot[i]] + GUARD;
        for (long k = 0; k < DATA; k++) sum = (sum ^ data[k]) * 1099511628211UL;
    }
    return sum;
}

/* The outcome in a process of its own, with the buffers where they are or swapped. 0 if it did not get that far. */
static int called(int swapped, unsigned long *sum, Under under, long n, long m, long length, unsigned long seed,
                  struct Claim *claim) {
    int ends[2];
    if (pipe(ends)) return 0;
    fflush(stdout);
    pid_t child = fork();
    if (child < 0) return 0;
    if (child == 0) {
        ualarm(100000, 0);
        slot[0] = swapped;
        slot[1] = 1 - swapped;
        unsigned long made = outcome(under, n, m, length, seed, claim);
        _exit(write(ends[1], &made, sizeof made) == sizeof made ? 0 : 4);
    }
    close(ends[1]);
    int got = read(ends[0], sum, sizeof *sum) == sizeof *sum;
    close(ends[0]);
    int status;
    return waitpid(child, &status, 0) == child && got;
}

int main(int argc, char **argv) {
    struct sigaction action;
    memset(&action, 0, sizeof action);
    action.sa_sigaction = fault;
    action.sa_flags = SA_SIGINFO;
    sigaction(SIGSEGV, &action, 0);
    sigaction(SIGBUS, &action, 0);
    for (int i = 0; i < 2; i++) {
        region[i] = mmap(0, 2 * GUARD + DATA, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
        if (region[i] == MAP_FAILED) return 2;
    }
    if (argc < 2) return 2;
    FILE *cases = fopen(argv[1], "r");
    if (!cases) return 2;
    char name[32];
    long n, m, length;
    unsigned long seed;
    struct Claim claim[2];
    long ran = 0, crashed = 0, moved = 0;
    while (fscanf(cases, "%31s %ld %ld %ld %lu", name, &n, &m, &length, &seed) == 5) {
        for (int i = 0; i < 2; i++)
            if (fscanf(cases, "%d %ld %d %ld %d %d %d", &claim[i].read_sort, &claim[i].read, &claim[i].write_sort,
                       &claim[i].write, &claim[i].before, &claim[i].counts, &claim[i].back) != 7) return 2;
        Under under = 0;
        for (struct Entry *e = table; e->name; e++)
            if (!strcmp(e->name, name)) under = e->under;
        if (!under) return 2;
        for (int mode = 0; mode < 3; mode++) {
            fflush(stdout);
            pid_t child = fork();
            if (child < 0) return 2;
            if (child == 0) {
                ualarm(100000, 0);
                call(under, mode, n, m, length, seed, claim);
            }
            int status;
            if (waitpid(child, &status, 0) != child) return 2;
            ran++;
            if (WIFEXITED(status) && WEXITSTATUS(status) == 3) printf("FAULT %s %ld %ld %ld %lu mode %d\n",
                name, n, m, length, seed, mode);
            else if (!WIFEXITED(status) || WEXITSTATUS(status) != 0) crashed++;
        }
        if (claim[0].counts || claim[1].counts) continue;
        unsigned long here, there;
        if (!called(0, &here, under, n, m, length, seed, claim)) continue;
        if (!called(1, &there, under, n, m, length, seed, claim)) continue;
        moved++;
        if (here != there) printf("MOVED %s %ld %ld %ld %lu\n", name, n, m, length, seed);
    }
    printf("ran %ld crashed %ld moved %ld\n", ran, crashed, moved);
    return 0;
}
