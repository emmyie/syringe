// The target of a jump is worked out once, before a loop, where two ways meet, and what told the entries apart is
// gone by the time the loop comes round. Printed as by forms.c.
#include <stdio.h>

#define WAY __attribute__((noinline))
WAY void h0(long id) { printf("%ld\n", id); }
WAY void h1(long id) { printf("%ld\n", id + 1 - 1); }
WAY void h2(long id) { printf("%ld\n", id + 2 - 2); }
WAY void h3(long id) { printf("%ld\n", id + 3 - 3); }

// The target is worked out once, before a loop, where two ways meet; the index does not stay where it was.
void s0(long x);
__asm__(
    ".text\n"
    ".globl s0\n"
    ".type s0, @function\n"
    "s0:\n"
    "    push %rbx\n"
    "    push %r12\n"
    "    sub $8, %rsp\n"
    "    mov %edi, %ecx\n"
    "    test $64, %edi\n"
    "    je 60f\n"
    "    shr $1, %ecx\n"
    "    and $7, %ecx\n"
    "    cmp $6, %ecx\n"
    "    ja 50f\n"
    "    jmp 61f\n"
    "60: and $7, %ecx\n"
    "    cmp $6, %ecx\n"
    "    ja 50f\n"
    "61: lea 99f(%rip), %rax\n"
    "    movslq (%rax,%rcx,4), %rbx\n"
    "    add %rax, %rbx\n"
    "    mov $2, %r12d\n"
    "62: jmp *%rbx\n"
    "2:  mov $4000, %edi\n"
    "    call h0\n"
    "    jmp 30f\n"
    "3:  mov $4001, %edi\n"
    "    call h1\n"
    "    jmp 30f\n"
    "4:  mov $4002, %edi\n"
    "    call h2\n"
    "    jmp 30f\n"
    "5:  mov $4003, %edi\n"
    "    call h3\n"
    "    jmp 30f\n"
    "6:  mov $4004, %edi\n"
    "    call h0\n"
    "    jmp 30f\n"
    "7:  mov $4005, %edi\n"
    "    call h1\n"
    "    jmp 30f\n"
    "8:  mov $4006, %edi\n"
    "    call h2\n"
    "    jmp 30f\n"
    "30: dec %r12d\n"
    "    jne 62b\n"
    "    jmp 51f\n"
    "50: mov $4099, %edi\n"
    "    call h0\n"
    "51: add $8, %rsp\n"
    "    pop %r12\n"
    "    pop %rbx\n"
    "    ret\n"
    ".size s0, . - s0\n"
    ".section .rodata\n"
    ".align 4\n"
    "99: .long 2b - 99b, 3b - 99b, 4b - 99b, 5b - 99b, 6b - 99b, 7b - 99b, 8b - 99b\n"
    ".text\n");

int main(void) {
    static const long values[] = {0, 1, 2, 3, 4, 5, 6, 7, 8, 63, 64, 65, 66, 71, 77, 78, 79, 127, 128};
    for (unsigned i = 0; i < sizeof values / sizeof *values; i++) {
        printf("0 %ld ", values[i]);
        s0(values[i]);
    }
    return 0;
}
