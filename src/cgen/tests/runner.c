/* Runs the functions of a batch beside a stand-in for everything they call. See against_machine.py. */
#define _GNU_SOURCE
#include <setjmp.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <unistd.h>

extern char *const table[];
extern const char *const narrow[];

enum { OWN = 0x700000, OWN_BY = 0x10000, OWN_MOST = 64, DATA = 0x600000, CONSTANTS = 0x610000, NEIGHBOURS = 0x620000, APART = 0x630000, CODE = 0x500000, SIZE = 0x1000, PICTURES = 16 };

static uint64_t pictures[PICTURES][1024];
static int picture;
/* How many variables have a page of their own, and what is in these pages at first. */
static int pages;
static int moved;
static uint64_t places[SIZE / 8], leads[SIZE / 8];
static uint64_t own[PICTURES][OWN_MOST][512];
static char *at;                /* the next word of what has to happen */
static char problem[400];
static sigjmp_buf out;
static volatile sig_atomic_t inside;
enum { RETURNED = 0, WRONG = 1, GONE = 2, SIGNAL = 3 };
static int caught;

uint64_t invoke(void *function, const uint64_t *words);
void stub(void);
asm(".globl invoke\ninvoke:\n"
    "push %rbp\nmov %rsp,%rbp\npush %rbx\nsub $8,%rsp\n"
    "mov %rdi,%rax\nmov %rsi,%r11\n"
    "push 88(%r11)\npush 80(%r11)\npush 72(%r11)\npush 64(%r11)\npush 56(%r11)\npush 48(%r11)\n"
    "mov (%r11),%rdi\nmov 8(%r11),%rsi\nmov 16(%r11),%rdx\nmov 24(%r11),%rcx\nmov 32(%r11),%r8\nmov 40(%r11),%r9\n"
    "call *%rax\nmov %rdx,second_given(%rip)\nlea -8(%rbp),%rsp\npop %rbx\npop %rbp\nret\n"
    /* What a callee may destroy is destroyed. */
    ".globl stub\nstub:\n"
    "lea 8(%rsp),%r10\npush %r9\npush %r8\npush %rcx\npush %rdx\npush %rsi\npush %rdi\n"
    "mov %rsp,%rdi\nmov %r10,%rsi\nmov %r11d,%edx\nsub $8,%rsp\ncall on_call\nadd $56,%rsp\n"
    "mov $0x5a5a5a5a5a5a5a5a,%rcx\nmov %rcx,%rdx\nmov %rcx,%rsi\nmov %rcx,%rdi\nmov %rcx,%r8\nmov %rcx,%r9\n"
    "mov second_result(%rip),%rdx\n"
    "mov %rcx,%r10\nmov %rcx,%r11\nret\n");

/* What lies in rdx after a function: the second part of its result, or noise. */
uint64_t second_given, second_result;

/* What the machine fills its memory with: core.noise. */
static uint64_t mixed(uint64_t z)
{
    z = (z ^ z >> 30) * 0xbf58476d1ce4e5b9u;
    z = (z ^ z >> 27) * 0x94d049bb133111ebu;
    return z ^ z >> 31;
}

static uint64_t noise(uint64_t a, uint64_t b, uint64_t c)
{
    uint64_t x = mixed(a + 0x9e3779b97f4a7c15u), y = mixed(x ^ (b + 0xbf58476d1ce4e5b9u));
    return mixed(y ^ (c + 0x94d049bb133111ebu));
}

static char *word(void)
{
    while (*at == ' ')
        at++;
    char *start = at;
    while (*at != ' ' && *at != '\n')
        at++;
    return start;
}

static uint64_t hexadecimal(void) { return strtoull(word(), 0, 16); }
static long decimal(void) { return strtol(word(), 0, 10); }

static void wrong(const char *what, uint64_t is, uint64_t should)
{
    snprintf(problem, sizeof problem, "%s is %llx, should be %llx", what, (unsigned long long)is, (unsigned long long)should);
    siglongjmp(out, WRONG);
}

static uint64_t memory_hash(void)
{
    uint64_t h = 0;
    for (int n = 0; n < (pages + 1) * (SIZE / 8); n++) {
        int page = n / (SIZE / 8) - 1, i = n % (SIZE / 8);
        uint64_t far = page < 0 ? 0 : OWN - DATA + (uint64_t)page * OWN_BY;
        uint64_t a = ((const uint64_t *)(DATA + far))[i], b = page < 0 ? pictures[picture][i] : own[picture][page][i];
        for (int k = 0; a != b && k < 8; k++) {
            uint64_t v = a >> 8 * k & 255;
            if (v == (b >> 8 * k & 255))
                continue;
            uint64_t x = (((far + i * 8 + k) << 8 | v) + 1) * 0x9e3779b97f4a7c15u;
            h += (x ^ x >> 29) * 0xbf58476d1ce4e5b9u;
        }
    }
    return h;
}

static void check_memory(void)
{
    word();
    uint64_t should = hexadecimal(), is = memory_hash();
    if (is != should)
        wrong("memory", is, should);
}

static uint64_t masked(uint64_t v, long bits) { return bits >= 64 ? v : v & (((uint64_t)1 << bits) - 1); }

/* Set while the texts of a table are compared, whose addresses come from the C. */
static volatile uint64_t comparing;

static const char *behind(uint64_t address)
{
    static char text[80];
    snprintf(text, sizeof text, "constant behind the argument %llx", (unsigned long long)address);
    return text;
}

static volatile long hung;

uint64_t on_call(uint64_t *registers, uint64_t *stack, unsigned callee)
{
    if (*at != 'C') {
        snprintf(problem, sizeof problem, "calls %u, should not: %.60s", callee, at);
        siglongjmp(out, WRONG);
    }
    word();
    uint64_t should = decimal();
    if (callee != should)
        wrong("callee", callee, should);
    char *kind;
    while (*(kind = word()) != 'H') {
        long place = decimal(), bits = decimal();
        uint64_t is = place < 6 ? registers[place] : stack[place - 6];
        if (*kind == 'K') {
            /* Constants without a name are in the C and so somewhere else. What counts is what stands there. */
            uint64_t v = hexadecimal();
            for (long i = 0; is != v && i < bits; i++)
                if (((volatile unsigned char *)is)[i] != ((unsigned char *)v)[i])
                    wrong(behind(v), ((unsigned char *)is)[i], ((unsigned char *)v)[i]);
            continue;
        }
        if (*kind == 'T') {
            /* A table: its texts are in the C too and so somewhere else, everything else is the same number. */
            uint64_t v = hexadecimal();
            char *kinds = word();
            comparing = v;
            for (long i = 0; is != v && i < bits; i++) {
                uint64_t there = ((volatile uint64_t *)is)[i], right = ((uint64_t *)v)[i];
                if (there != right && (kinds[i] != 't' || strcmp((char *)there, (char *)right) != 0))
                    wrong(behind(v), there, right);
            }
            comparing = 0;
            continue;
        }
        if (*kind == 'A') {
            uint64_t v = hexadecimal();
            if (masked(is, bits) != v)
                wrong("argument", masked(is, bits), v);
            continue;
        }
        char *bytes = word();
        for (long i = 0; i < bits; i++) {
            char two[3] = {bytes[2 * i], bytes[2 * i + 1], 0};
            if (two[0] != '?' && ((unsigned char *)is)[i] != strtoul(two, 0, 16))
                wrong("byte of a slot", ((unsigned char *)is)[i], strtoul(two, 0, 16));
        }
    }
    uint64_t hash = hexadecimal(), now = memory_hash();
    if (hash != now)
        wrong("memory at a call", now, hash);
    if (*word() == 'X')
        siglongjmp(out, GONE);
    uint64_t result = hexadecimal();
    second_result = 0x5a5a5a5a5a5a5a5au;
    char *next;
    while (*(next = word()) == 'W' || *next == 'D') {
        if (*next == 'D') {
            second_result = hexadecimal();
            continue;
        }
        long place = decimal(), count = decimal();
        uint64_t v = hexadecimal();
        memcpy((void *)(place < 6 ? registers[place] : stack[place - 6]), &v, count);
    }
    uint64_t offset = hexadecimal();
    uint32_t value = hexadecimal();
    memcpy((char *)DATA + offset, &value, 4);
    at++;
    return result;
}

static void on_signal(int number)
{
    if (!inside) {
        signal(number, SIG_DFL);
        return;
    }
    if (number == SIGALRM)
        hung++;
    if (comparing) {
        /* What stands where a text should be leads nowhere. */
        snprintf(problem, sizeof problem, "%s is no address", behind(comparing));
        siglongjmp(out, WRONG);
    }
    caught = number;
    siglongjmp(out, SIGNAL);
}

/* One run: 0, or 1 if something is wrong. *skipped counts faults that this way of compiling need not keep. */
static int run(void *function, const char *widen, char *start, const char *way, long *skipped)
{
    comparing = 0;
    uint64_t words[12];
    at = start + 1;
    picture = decimal();
    for (int i = 0; i < 12; i++)
        words[i] = hexadecimal();
    /* What is above a narrow argument is anything, but only from bit 32 on. */
    for (int i = 0; widen[i] && i < 12; i++) {
        uint32_t low = words[i];
        low = widen[i] == 'b' ? (uint8_t)low : widen[i] == 'B' ? (uint32_t)(int8_t)low
            : widen[i] == 'w' ? (uint16_t)low : widen[i] == 'W' ? (uint32_t)(int16_t)low : low;
        words[i] = words[i] >> 32 << 32 | low;
    }
    at++;
    memcpy((void *)DATA, pictures[picture], SIZE);
    for (int page = 0; page < pages; page++)
        memcpy((void *)(uint64_t)(OWN + page * OWN_BY), own[picture][page], SIZE);
    mprotect((void *)CONSTANTS, SIZE, PROT_READ | PROT_WRITE);
    memcpy((void *)CONSTANTS, pictures[picture] + 512, SIZE);
    for (int i = 0; i < moved; i++)
        memcpy((char *)CONSTANTS + places[i], &leads[i], 8);
    mprotect((void *)CONSTANTS, SIZE, PROT_READ);
    char *end = start;
    while (end[0] != 'Z' && !(end[-1] == '\n' && end[-2] == 'X' && end != start))
        end = strchr(end, '\n') + 1;
    int fault = end[0] == 'Z' && end[2] == 'f';
    /* A division by 0 or a load from nowhere is undefined in C. Only gcc keeps every one, if it does not optimize: clang
       leaves out a wide division by a constant 0 even then. */
    if (fault && strcmp(way, "O0")) {
        ++*skipped;
        return 0;
    }
    problem[0] = 0;
    caught = 0;
    ualarm(200000, 0);
    int how = sigsetjmp(out, 1);
    if (!how) {
        inside = 1;
        uint64_t is = invoke(function, words);
        inside = 0;
        if (at[0] != 'Z' || at[2] != 'r') {
            snprintf(problem, sizeof problem, "returns, should: %.60s", at);
            return 1;
        }
        at += 3;
        long bits = decimal();
        uint64_t should = hexadecimal();
        if (bits && masked(is, bits) != should) {
            snprintf(problem, sizeof problem, "result is %llx, should be %llx", (unsigned long long)masked(is, bits), (unsigned long long)should);
            return 1;
        }
        bits = decimal();
        should = hexadecimal();
        if (bits && masked(second_given, bits) != should) {
            snprintf(problem, sizeof problem, "second result is %llx, should be %llx", (unsigned long long)masked(second_given, bits), (unsigned long long)should);
            return 1;
        }
        how = sigsetjmp(out, 1);
        if (!how)
            check_memory();
    } else if (how == SIGNAL) {
        inside = 0;
        int right = at[0] == 'Z' && (at[2] == 's' ? caught == SIGILL || caught == SIGTRAP || caught == SIGABRT : at[2] == 'f' && caught != SIGALRM);
        if (!right) {
            snprintf(problem, sizeof problem, "signal %d, should: %.60s", caught, at);
            return 1;
        }
        at += 3;
        word(), word();
        how = sigsetjmp(out, 1);
        if (!how)
            check_memory();
    }
    inside = 0;
    return problem[0] != 0;
}

int main(int count, char **arguments)
{
    FILE *f = fopen(arguments[1], "r");
    fseek(f, 0, SEEK_END);
    long size = ftell(f);
    rewind(f);
    char *text = malloc(size + 2);
    if (count < 3 || fread(text + 1, 1, size, f) != (size_t)size)
        return 2;
    text[0] = '\n';
    text[size + 1] = 0;
    at = text + 1;
    for (int i = 0; i < PICTURES; i++) {
        for (int k = 0; k < 1024; k++)
            pictures[i][k] = hexadecimal();
        at = strchr(at, '\n') + 1;
    }
    int prot = PROT_READ | PROT_WRITE, flags = MAP_PRIVATE | MAP_ANONYMOUS | MAP_FIXED_NOREPLACE;
    char *code = mmap((void *)CODE, SIZE, prot, flags, -1, 0);
    if (code != (void *)CODE || mmap((void *)DATA, SIZE, prot, flags, -1, 0) != (void *)DATA
        || mmap((void *)CONSTANTS, SIZE, prot, flags, -1, 0) != (void *)CONSTANTS
        || mmap((void *)NEIGHBOURS, SIZE, prot, flags, -1, 0) != (void *)NEIGHBOURS
        || mmap((void *)APART, SIZE, prot, flags, -1, 0) != (void *)APART)
        return 3;
    for (int page = 0; page < OWN_MOST; page++) {
        uint64_t start = OWN + page * OWN_BY;
        if (mmap((void *)start, SIZE, prot, flags, -1, 0) != (void *)start)
            return 3;
        for (int i = 0; i < PICTURES; i++)
            for (int k = 0; k < SIZE / 8; k++)
                own[i][page][k] = noise(i, 0, (start >> 3) + k);
    }
    /* Of each pair of arrays the second one is moved away, and where it was is something else. */
    for (int i = 0; i < 0x100; i++) {
        int second = i % 64 / (4 << i / 64) == 1;
        ((unsigned char *)NEIGHBOURS)[i] = second ? 0xee : i * 37 + 11;
        ((unsigned char *)APART)[i] = second ? i * 37 + 11 : 0xdd;
    }
    for (unsigned i = 0; i < 64; i++) {
        /* mov $i, %r11d; jmp *pointer at the end of the page */
        unsigned char bytes[12] = {0x41, 0xbb, i, 0, 0, 0, 0xff, 0x25};
        int32_t far = SIZE - 8 - (i * 16 + 12);
        memcpy(bytes + 8, &far, 4);
        memcpy(code + i * 16, bytes, 12);
    }
    void (*to)(void) = stub;
    memcpy(code + SIZE - 8, &to, 8);
    mprotect(code, SIZE, PROT_READ | PROT_EXEC);
    static char other[1 << 16];
    sigaltstack(&(stack_t){.ss_sp = other, .ss_size = sizeof other}, 0);
    struct sigaction action = {.sa_handler = on_signal, .sa_flags = SA_ONSTACK | SA_NODEFER};
    int signals[] = {SIGSEGV, SIGBUS, SIGFPE, SIGILL, SIGTRAP, SIGABRT, SIGALRM};
    for (int i = 0; i < 7; i++)
        sigaction(signals[i], &action, 0);
    char *next = at;
    long skipped = 0, shown = 0, ran = 0;
    /* Enough is enough: a function that hangs takes a while. Who reads this knows which ones may differ, so it gets all. */
    for (long n = 0; *next == 'T' && hung < 20; n++) {
        char *more;
        long id = strtol(next + 2, &more, 10);
        pages = strtol(more, 0, 10);
        next = strchr(next, '\n') + 1;
        /* Words of the constants that this function has otherwise. */
        moved = 0;
        for (; *next == 'W'; next = strchr(next, '\n') + 1) {
            at = next + 1;
            places[moved] = hexadecimal();
            leads[moved++] = hexadecimal();
        }
        char *runs = next;
        for (int way = 0; way < 2; way++) {
            int failed = 0, inputs = 0;
            for (next = runs; *next == 'R' || *next == 'C' || *next == 'Z'; next = strchr(next, '\n') + 1) {
                if (*next != 'R')
                    continue;
                inputs++;
                ran++;
                if (failed || !run(table[2 * n + way], narrow[2 * n + way], next, arguments[2], &skipped))
                    continue;
                failed = 1;
                shown++;
                printf("%ld%c input %d: %s\n", id, 'a' + way, inputs, problem);
            }
        }
    }
    if (*next)
        printf("the cases go on: %.60s\n", next);
    printf("ran %ld\nskipped %ld\n", ran, skipped);
    return shown != 0;
}
