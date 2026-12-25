// A call of a function that returns, with a register pushed, and then straight on into the next function, which pops
// it: hand-written code.
        .intel_syntax noprefix
        .text
        .globl helper, framed, framed_tail, main
        .p2align 4
        .type helper,@function
helper: ret
        .size helper,.-helper
        .p2align 4
        .type framed,@function
framed: push rbx
        mov rbx, rdi
        call helper
        .size framed,.-framed
        .type framed_tail,@function
framed_tail:
        lea rax, [rbx+5]
        pop rbx
        ret
        .size framed_tail,.-framed_tail
        .p2align 4
        .type main,@function
main:   sub rsp, 8
        mov edi, 37
        call framed
        add eax, 100
        add rsp, 8
        ret
        .size main,.-main
        .section .note.GNU-stack,"",@progbits
