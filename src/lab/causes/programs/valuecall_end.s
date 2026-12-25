# Functions that call through a pointer and run on into the next one, with the stack as at the start or not.
# Nothing behind the call may be lost.
        .intel_syntax noprefix
        .text
        .globl level, level_tail, framed, framed_tail, use_level, use_framed, nop_cb, main
        .p2align 4
        .type nop_cb,@function
nop_cb: ret
        .size nop_cb,.-nop_cb
        .p2align 4
        .type level,@function
level:  call rdi
        .size level,.-level
        .type level_tail,@function
level_tail:
        mov eax, 7
        ret
        .size level_tail,.-level_tail
        .p2align 4
        .type framed,@function
framed: push rbx
        mov rbx, rsi
        call rdi
        .size framed,.-framed
        .type framed_tail,@function
framed_tail:
        mov rax, rbx
        add rax, 5
        pop rbx
        ret
        .size framed_tail,.-framed_tail
        .p2align 4
        .type use_level,@function
use_level:
        sub rsp, 8
        lea rdi, [rip+nop_cb]
        call level
        add eax, 100
        add rsp, 8
        ret
        .size use_level,.-use_level
        .p2align 4
        .type use_framed,@function
use_framed:
        sub rsp, 8
        lea rdi, [rip+nop_cb]
        mov esi, 37
        call framed
        add eax, 100
        add rsp, 8
        ret
        .size use_framed,.-use_framed
        .p2align 4
        .type main,@function
main:   sub rsp, 8
        call use_level
        mov rbx, rax
        call use_framed
        add eax, ebx
        add rsp, 8
        ret
        .size main,.-main
        .section .note.GNU-stack,"",@progbits
