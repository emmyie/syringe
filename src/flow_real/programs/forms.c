// Switches whose index is worked out in less plain ways: masked, mixed with other numbers, narrowed, taken from
// memory that can change, or set long before the jump. Each way ends in a call with its own number, so what the
// program prints says which way each value went.
#include <stdio.h>

#define WAY __attribute__((noinline))
WAY void h0(long id) { printf("%ld\n", id); }
WAY void h1(long id) { printf("%ld\n", id + 1 - 1); }
WAY void h2(long id) { printf("%ld\n", id + 2 - 2); }
WAY void h3(long id) { printf("%ld\n", id + 3 - 3); }
volatile long noise;
long changing[4] = {12, 3, 14, 9};
int changing32[8] = {5, 2, 7, 0, 1, 6, 3, 4};
unsigned char changing8[16] = {9, 1, 14, 6, 3, 11, 0, 8, 13, 2, 7, 15, 4, 10, 5, 12};

#define EIGHT(base) \
    case 0: h0(base + 0); break; \
    case 1: noise += 3; h1(base + 1); break; \
    case 2: noise ^= 5; h2(base + 2); break; \
    case 3: h3(base + 3); break; \
    case 4: noise += 11; h0(base + 4); break; \
    case 5: h1(base + 5); break; \
    case 6: noise ^= 9; h2(base + 6); break; \
    case 7: noise += 1; h3(base + 7); break;

#define SIX(base) \
    case 0: h0(base + 0); break; \
    case 1: noise += 3; h1(base + 1); break; \
    case 2: noise ^= 5; h2(base + 2); break; \
    case 3: h3(base + 3); break; \
    case 4: noise += 11; h0(base + 4); break; \
    case 5: h1(base + 5); break;

// The mask is the whole bound.
WAY void s0(long x) {
    switch (x & 7) {
        EIGHT(100)
    }
    noise++;
}

// Masked, then checked against less.
WAY void s1(long x) {
    switch ((unsigned)x & 7) {
        SIX(200)
    default: h2(299); break;
    }
}

// The index comes from a table that can change.
WAY void s2(long x) {
    switch ((changing[x & 3] ^ 0xb) & 7) {
        EIGHT(300)
    }
}

WAY void s3(long x) {
    switch ((changing32[x & 7] - 2) & 7) {
        SIX(400)
    default: h0(499); break;
    }
}

WAY void s4(long x) {
    switch (changing8[x & 15] & 7) {
        EIGHT(500)
    }
}

// Subtraction before the compare, both ways round.
WAY void s5(long x) {
    switch ((int)x - 40) {
        SIX(600)
    default: h1(699); break;
    }
}

WAY void s6(long x) {
    switch (500 - x) {
        SIX(700)
    default: h1(799); break;
    }
}

// Cases far up in 64 bits.
WAY void s7(long x) {
    switch (x ^ 0x5a5a) {
    case (1L << 40) + 0: h0(800); break;
    case (1L << 40) + 1: noise += 2; h1(801); break;
    case (1L << 40) + 2: h2(802); break;
    case (1L << 40) + 3: noise += 4; h3(803); break;
    case (1L << 40) + 4: h0(804); break;
    case (1L << 40) + 5: noise += 6; h1(805); break;
    default: h2(899); break;
    }
}

// Sign extension of a narrow value.
WAY void s8(long x) {
    switch ((signed char)x) {
    case -3: h0(900); break;
    case -2: noise += 2; h1(901); break;
    case -1: h2(902); break;
    case 0: noise += 4; h3(903); break;
    case 1: h0(904); break;
    case 2: noise += 6; h1(905); break;
    default: h2(999); break;
    }
}

WAY void s9(long x) {
    switch ((short)(x * 3)) {
    case -9: h0(1000); break;
    case -6: noise += 2; h1(1001); break;
    case -3: h2(1002); break;
    case 0: noise += 4; h3(1003); break;
    case 3: h0(1004); break;
    case 6: noise += 6; h1(1005); break;
    default: h2(1099); break;
    }
}

// A byte, so the type bounds it.
WAY void s10(long x) {
    switch ((unsigned char)(x ^ 0x5a)) {
    case 0x5a: h0(1100); break;
    case 0x5b: noise += 2; h1(1101); break;
    case 0x58: h2(1102); break;
    case 0x59: noise += 4; h3(1103); break;
    case 0x5e: h0(1104); break;
    case 0x5f: noise += 6; h1(1105); break;
    default: h2(1199); break;
    }
}

// Remainders, without sign and with it.
WAY void s11(long x) {
    switch ((unsigned long)x % 6) {
        SIX(1200)
    }
}

WAY void s12(long x) {
    switch (x % 7) {
    case -2: h0(1300); break;
    case -1: noise += 2; h1(1301); break;
    case 0: h2(1302); break;
    case 1: noise += 4; h3(1303); break;
    case 2: h0(1304); break;
    case 3: noise += 6; h1(1305); break;
    case 4: h3(1306); break;
    default: h2(1399); break;
    }
}

// Masked before a loop and many branches, switched on after them.
WAY void s13(long x) {
    long k = x & 7;
    long rounds = (x >> 3) & 3;
    for (long i = 0; i < rounds; i++) {
        if ((x + i) & 1) noise += 3; else h0(1490);
        if (x > 50) noise ^= 1;
        if (x < -50) noise ^= 2; else h1(1491);
    }
    if (x & 64) h2(1492);
    if (x & 128) h3(1493);
    if (x & 256) h0(1494);
    switch (k) {
        EIGHT(1400)
    }
}

// The same inside a loop that does not change it.
WAY void s14(long x) {
    unsigned k = (unsigned)x & 7;
    for (int i = 0; i < 3; i++) {
        switch (k) {
            EIGHT(1500)
        }
    }
}

// Worked out in two ways before one switch.
WAY void s15(long x) {
    long k;
    if (x & 1) k = (x >> 1) & 7;
    else k = (changing[(x >> 1) & 3] + x) & 7;
    switch (k) {
        EIGHT(1600)
    }
}

// Two switches on one value, one inside a case of the other.
WAY void s16(long x) {
    unsigned long r = (unsigned long)x * 2654435761UL;
    unsigned k = r & 7;
    switch ((x >> 4) & 3) {
    case 0:
        switch (k) {
            EIGHT(1700)
        }
        break;
    case 1:
        noise += r >> 8;
        switch (k) {
            EIGHT(1800)
        }
        break;
    case 2: h1(1910); break;
    default: h2(1911); break;
    }
}

// Labels in a table, taken by a jump of the program's own.
WAY void s17(long x) {
    static const void *const to[4] = {&&a, &&b, &&c, &&d};
    goto *to[x & 3];
a:
    h0(2000);
    return;
b:
    h1(2001);
    return;
c:
    h2(2002);
    return;
d:
    h3(2003);
}

// An index of two masked pieces.
WAY void s18(long x) {
    switch (((x & 3) << 1) | ((x >> 5) & 1)) {
        EIGHT(2100)
    }
}

// A check of the low byte of what is indexed with in full.
WAY void s19(long x) {
    unsigned k = (unsigned)x;
    if ((unsigned char)(k & 7) > 5) {
        h0(2299);
        return;
    }
    switch (k & 7) {
        SIX(2200)
    default: __builtin_unreachable();
    }
}

// Read from memory in one of several places, checked once behind all of them, and used up by the dispatch.
volatile int mode_a = 1, mode_b = 3, mode_c = 4;
__attribute__((noinline, noipa)) void note(long x) { noise += x; }
WAY void s20(long x) {
    int k;
    if (x > 40) { note(1); k = mode_a + (int)0; } else if (x > 0) { note(2); note(3); k = mode_b; }
    else { note(4); k = mode_c; }
    switch (k) {
        SIX(2400)
    default: h0(2499); break;
    }
}

// Set by a 32-bit operation before a loop, checked there as 32 bits and used as 64 bits.
volatile unsigned nine = 9;
WAY void s21(long x) {
    unsigned k = (unsigned)x % nine;
    for (long i = 0; i < ((x >> 3) & 3); i++) { note(i); if (i & x) h0(2590); }
    if (k > 5) { h0(2599); return; }
    switch (k) {
        SIX(2500)
    default: __builtin_unreachable();
    }
}

// One way gives the index a smaller range, or a single number, so the check behind both bounds nothing on it.
int hue, tone;
WAY void s22(long x) {
    int k = (int)x;
    if (x & 1) k = x & 2;
    switch (k & 7) {
        EIGHT(2600)
    }
}

WAY void s23(long x) {
    int k = (int)x;
    if (x & 1) k = 5;
    switch (k & 7) {
        EIGHT(2700)
    }
}

// Cut to three bits before a loop, and every value has a case: no check anywhere.
WAY void s24(long x) {
    unsigned which = ((unsigned)x & 7) ^ 4;
    for (long i = 0; i < ((x >> 3) & 3); i++) note(i);
    switch (which) {
        EIGHT(2800)
    }
}

// The same with the switch in the loop.
WAY void s25(long x) {
    unsigned which = ((unsigned)x & 7) ^ 4;
    for (long i = 0; i < ((x >> 3) & 3) + 1; i++) {
        switch (which) {
            EIGHT(2900)
        }
        note(i);
    }
}

// Two copies of the index: the check reads one, the table is read with the other.
void s26(long x);
__asm__(
    ".text\n"
    ".globl s26\n"
    ".type s26, @function\n"
    "s26:\n"
    "    push %rbx\n"
    "    push %r12\n"
    "    push %r13\n"
    "    mov %edi, %ebx\n"
    "    and $7, %ebx\n"
    "    mov %ebx, %r12d\n"
    "    mov $2, %r13d\n"
    "1:  mov %ebx, %edx\n"
    "    cmp $5, %edx\n"
    "    ja 8f\n"
    "    lea 9f(%rip), %rax\n"
    "    movslq (%rax,%r12,4), %rdx\n"
    "    add %rax, %rdx\n"
    "    jmp *%rdx\n"
    "2:  mov $3000, %edi\n"
    "    call h0\n"
    "    jmp 8f\n"
    "3:  mov $3001, %edi\n"
    "    call h1\n"
    "    jmp 8f\n"
    "4:  mov $3002, %edi\n"
    "    call h2\n"
    "    jmp 8f\n"
    "5:  mov $3003, %edi\n"
    "    call h3\n"
    "    jmp 8f\n"
    "6:  mov $3004, %edi\n"
    "    call h0\n"
    "    jmp 8f\n"
    "7:  mov $3005, %edi\n"
    "    call h1\n"
    "8:  dec %r13d\n"
    "    jne 1b\n"
    "    mov $3010, %edi\n"
    "    call h0\n"
    "    pop %r13\n"
    "    pop %r12\n"
    "    pop %rbx\n"
    "    ret\n"
    ".size s26, . - s26\n"
    ".section .rodata\n"
    ".align 4\n"
    "9:  .long 2b - 9b, 3b - 9b, 4b - 9b, 5b - 9b, 6b - 9b, 7b - 9b\n"
    ".text\n");

// One case in a loop leaves what the index is cut from below 8 already; the mask in front of the jump bounds it.
WAY void s27(long x) {
    unsigned k = (unsigned)x;
    for (long i = 0; i < ((x >> 3) & 3) + 1; i++) {
        switch (k & 7) {
        case 0: h0(3100); break;
        case 1: noise += 3; h1(3101); break;
        case 2: k &= 15; k >>= 1; h2(3102); break;
        case 3: h3(3103); break;
        case 4: noise += 11; h0(3104); break;
        case 5: h1(3105); break;
        case 6: noise ^= 9; h2(3106); break;
        case 7: noise += 1; h3(3107); break;
        }
    }
}

// Every way sets the index for the next round, one of them by adding.
WAY void s28(long x) {
    unsigned which = (unsigned)x & 7;
    for (long i = 0; i < ((x >> 3) & 3) + 1; i++) {
        switch (which) {
        case 0: h0(3200); break;
        case 1: h1(3201); which = 4; break;
        case 2: h2(3202); break;
        case 3: h3(3203); which = (unsigned)(x & 3) + 2; break;
        case 4: h0(3204); break;
        case 5: h1(3205); which = (x > i) + 2; break;
        case 6: h2(3206); which = (unsigned)(x ^ i) & 7; break;
        case 7: h3(3207); break;
        }
    }
}

// Cut to three bits before a loop that wants every register, so that the index waits on the stack.
WAY void s29(long x) {
    unsigned which = (unsigned)x & 7;
    for (long i = 0; i < ((x >> 3) & 3); i++) {
        __asm__ volatile("" ::: "rax", "rbx", "rcx", "rdx", "rsi", "rdi", "r8", "r9", "r10", "r11", "r12", "r13",
            "r14", "r15");
        note(i);
    }
    switch (which) {
        EIGHT(3300)
    }
}

// The same value in two registers, one read by the check and one by the dispatch, in a loop.
WAY void s30(long x) {
    int k = (int)x;
    for (long i = 0; i < ((x >> 3) & 3) + 1; i++) {
        switch (k) {
            SIX(3400)
        default: h0(3499); break;
        }
        note(i);
    }
}

// The index stays as it is through a loop, so that where to go can be worked out once, before it.
WAY void s31(long x) {
    unsigned long which = (unsigned long)x & 7;
    for (long i = 0; i < ((x >> 3) & 3) + 1; i++) {
        switch (which) {
        case 0: h0(3500); break;
        case 1: h0(3501 + i * 10); break;
        case 2: h0(3502); h0(i); break;
        case 3: h0(3503 ^ i); break;
        case 4: h0(3504); break;
        case 5: h0(3505 + i * 65); break;
        case 6: h0(3506); break;
        case 7: h0(3587 - i); break;
        }
    }
}

// The index waits in a stack slot over a loop, and is checked as 32 bits when it is back.
void s32(long x);
__asm__(
    ".text\n"
    ".globl s32\n"
    ".type s32, @function\n"
    "s32:\n"
    "    sub $24, %rsp\n"
    "    mov %edi, %eax\n"
    "    and $7, %eax\n"
    "    mov %rax, (%rsp)\n"
    "    movq $2, 8(%rsp)\n"
    "1:  xor %edi, %edi\n"
    "    call note\n"
    "    decq 8(%rsp)\n"
    "    jg 1b\n"
    "    mov (%rsp), %rsi\n"
    "    cmp $6, %esi\n"
    "    ja 50f\n"
    "    lea 9f(%rip), %rax\n"
    "    movslq (%rax,%rsi,4), %rdx\n"
    "    add %rax, %rdx\n"
    "    jmp *%rdx\n"
    "2:  mov $3600, %edi\n"
    "    call h0\n"
    "    jmp 51f\n"
    "3:  mov $3601, %edi\n"
    "    call h1\n"
    "    jmp 51f\n"
    "4:  mov $3602, %edi\n"
    "    call h2\n"
    "    jmp 51f\n"
    "5:  mov $3603, %edi\n"
    "    call h3\n"
    "    jmp 51f\n"
    "6:  mov $3604, %edi\n"
    "    call h0\n"
    "    jmp 51f\n"
    "7:  mov $3605, %edi\n"
    "    call h1\n"
    "    jmp 51f\n"
    "8:  mov $3606, %edi\n"
    "    call h2\n"
    "    jmp 51f\n"
    "50: mov $3699, %edi\n"
    "    call h0\n"
    "51: add $24, %rsp\n"
    "    ret\n"
    ".size s32, . - s32\n"
    ".section .rodata\n"
    ".align 4\n"
    "9:  .long 2b - 9b, 3b - 9b, 4b - 9b, 5b - 9b, 6b - 9b, 7b - 9b, 8b - 9b\n"
    ".text\n");

// On one way the index waits in a slot of one byte while a function is called.
void s33(long x);
__asm__(
    ".text\n"
    ".globl s33\n"
    ".type s33, @function\n"
    "s33:\n"
    "    push %rbx\n"
    "    push %rbp\n"
    "    sub $24, %rsp\n"
    "    mov %edi, %ebx\n"
    "    movq $3, 8(%rsp)\n"
    "    mov %ebx, %edx\n"
    "    and $7, %edx\n"
    "1:  movzbl %dl, %ebp\n"
    "    lea 9f(%rip), %rax\n"
    "    movslq (%rax,%rbp,4), %rcx\n"
    "    add %rax, %rcx\n"
    "    jmp *%rcx\n"
    "2:  mov $3700, %edi\n"
    "    call h0\n"
    "    jmp 40f\n"
    "3:  mov $3701, %edi\n"
    "    call h1\n"
    "    jmp 40f\n"
    "4:  mov $3702, %edi\n"
    "    call h2\n"
    "    jmp 40f\n"
    "5:  mov $3703, %edi\n"
    "    call h3\n"
    "    jmp 40f\n"
    "6:  mov $3704, %edi\n"
    "    call h0\n"
    "    jmp 40f\n"
    "7:  mov $3705, %edi\n"
    "    call h1\n"
    "    jmp 40f\n"
    "8:  mov $3706, %edi\n"
    "    call h2\n"
    "    jmp 40f\n"
    "30: mov %ebx, %edx\n"
    "    and $7, %edx\n"
    "    mov %dl, 4(%rsp)\n"
    "    mov $3707, %edi\n"
    "    call h0\n"
    "    decq 8(%rsp)\n"
    "    jle 41f\n"
    "    movzbl 4(%rsp), %edx\n"
    "    jmp 1b\n"
    "40: inc %ebx\n"
    "    decq 8(%rsp)\n"
    "    jle 41f\n"
    "    mov %ebx, %edx\n"
    "    and $7, %edx\n"
    "    jmp 1b\n"
    "41: add $24, %rsp\n"
    "    pop %rbp\n"
    "    pop %rbx\n"
    "    ret\n"
    ".size s33, . - s33\n"
    ".section .rodata\n"
    ".align 4\n"
    "9:  .long 2b - 9b, 3b - 9b, 4b - 9b, 5b - 9b, 6b - 9b, 7b - 9b, 8b - 9b, 30b - 9b\n"
    ".text\n");

// The check reads a copy of the index in a stack slot, the table is read with another copy in a register.
void s34(long x);
__asm__(
    ".text\n"
    ".globl s34\n"
    ".type s34, @function\n"
    "s34:\n"
    "    push %rbx\n"
    "    sub $16, %rsp\n"
    "    mov %edi, %ebx\n"
    "    and $7, %ebx\n"
    "    mov %ebx, %ecx\n"
    "    mov %ebx, 12(%rsp)\n"
    "    movq $2, (%rsp)\n"
    "1:  cmpl $5, 12(%rsp)\n"
    "    ja 8f\n"
    "    lea 9f(%rip), %rax\n"
    "    movslq (%rax,%rcx,4), %rdx\n"
    "    add %rax, %rdx\n"
    "    jmp *%rdx\n"
    "2:  mov $3800, %edi\n"
    "    call h0\n"
    "    jmp 8f\n"
    "3:  mov $3801, %edi\n"
    "    call h1\n"
    "    jmp 8f\n"
    "4:  mov $3802, %edi\n"
    "    call h2\n"
    "    jmp 8f\n"
    "5:  mov $3803, %edi\n"
    "    call h3\n"
    "    jmp 8f\n"
    "6:  mov $3804, %edi\n"
    "    call h0\n"
    "    jmp 8f\n"
    "7:  mov $3805, %edi\n"
    "    call h1\n"
    "    jmp 8f\n"
    "8:  mov %ebx, %ecx\n"
    "    decq (%rsp)\n"
    "    jne 1b\n"
    "    mov $3810, %edi\n"
    "    call h0\n"
    "    add $16, %rsp\n"
    "    pop %rbx\n"
    "    ret\n"
    ".size s34, . - s34\n"
    ".section .rodata\n"
    ".align 4\n"
    "9:  .long 2b - 9b, 3b - 9b, 4b - 9b, 5b - 9b, 6b - 9b, 7b - 9b\n"
    ".text\n");

// The index comes back from its slot before a loop that dispatches on it.
void s35(long x);
__asm__(
    ".text\n"
    ".globl s35\n"
    ".type s35, @function\n"
    "s35:\n"
    "    sub $24, %rsp\n"
    "    mov %edi, %eax\n"
    "    and $7, %eax\n"
    "    mov %eax, 4(%rsp)\n"
    "    push %rbx\n"
    "    push %r12\n"
    "    mov %edi, %ebx\n"
    "    xor %edi, %edi\n"
    "    call note\n"
    "    mov 20(%rsp), %ebx\n"
    "    mov $2, %r12d\n"
    "1:  lea 99f(%rip), %rax\n"
    "    movslq (%rax,%rbx,4), %rdx\n"
    "    add %rax, %rdx\n"
    "    jmp *%rdx\n"
    "2:  mov $3900, %edi\n"
    "    call h0\n"
    "    jmp 30f\n"
    "3:  mov $3901, %edi\n"
    "    call h1\n"
    "    jmp 30f\n"
    "4:  mov $3902, %edi\n"
    "    call h2\n"
    "    jmp 30f\n"
    "5:  mov $3903, %edi\n"
    "    call h3\n"
    "    jmp 30f\n"
    "6:  mov $3904, %edi\n"
    "    call h0\n"
    "    jmp 30f\n"
    "7:  mov $3905, %edi\n"
    "    call h1\n"
    "    jmp 30f\n"
    "8:  mov $3906, %edi\n"
    "    call h2\n"
    "    jmp 30f\n"
    "9:  mov $3907, %edi\n"
    "    call h3\n"
    "    jmp 30f\n"
    "30: dec %r12d\n"
    "    jne 1b\n"
    "    pop %r12\n"
    "    pop %rbx\n"
    "    add $24, %rsp\n"
    "    ret\n"
    ".size s35, . - s35\n"
    ".section .rodata\n"
    ".align 4\n"
    "99: .long 2b - 99b, 3b - 99b, 4b - 99b, 5b - 99b, 6b - 99b, 7b - 99b, 8b - 99b, 9b - 99b\n"
    ".text\n");

typedef void (*switching)(long);
static const switching all[] = {s0, s1, s2, s3, s4, s5, s6, s7, s8, s9, s10, s11, s12, s13, s14, s15, s16, s17, s18, s19, s20, s21, s22, s23, s24, s25, s26, s27, s28,
    s29, s30, s31, s32, s33, s34, s35};

int main(void) {
    static const long values[] = {
        -1000, -200, -129, -128, -100, -65, -51, -41, -10, -9, -8, -7, -6, -5, -4, -3, -2, -1, 0, 1, 2, 3, 4, 5, 6,
        7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 23, 31, 32, 33, 39, 40, 41, 42, 43, 44, 45, 46, 47,
        48, 63, 64, 90, 127, 128, 129, 191, 255, 256, 257, 320, 383, 448, 494, 495, 496, 497, 498, 499, 500, 501,
        0x5a5a, (1L << 40) ^ 0x5a5a, ((1L << 40) + 1) ^ 0x5a5a, ((1L << 40) + 2) ^ 0x5a5a,
        ((1L << 40) + 3) ^ 0x5a5a, ((1L << 40) + 4) ^ 0x5a5a, ((1L << 40) + 5) ^ 0x5a5a,
        ((1L << 40) + 6) ^ 0x5a5a, 65533, 65536, 4294967295L};
    for (unsigned f = 0; f < sizeof all / sizeof *all; f++) {
        for (unsigned i = 0; i < sizeof values / sizeof *values; i++) {
            printf("%u %ld ", f, values[i]);
            all[f](values[i]);
        }
    }
    return 0;
}
