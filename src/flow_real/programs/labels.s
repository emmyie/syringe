// "bare" is called and was given no type. "idle" is a label like it that nothing uses.
        .text
        .globl bare
bare:   ret
        .p2align 4
        .globl main
        .type main,@function
main:   sub $8, %rsp
        call bare
        .globl idle
idle:   add $8, %rsp
        xor %eax, %eax
        ret
        .size main, . - main
        .section .note.GNU-stack,"",@progbits
