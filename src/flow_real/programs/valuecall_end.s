// Calls through a pointer that come back and run on into the function behind them: hand-written code. "level" has the
// stack as at its start at the call, "framed" has not.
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
// "hop" returns only by running on into what follows it, so it is not known to come back. "over" calls it with a
// register pushed, just before another function.
        .globl hop, hop_tail, over, over_tail
        .p2align 4
        .type hop,@function
hop:    xor eax, eax
        .size hop,.-hop
        .type hop_tail,@function
hop_tail:
        ret
        .size hop_tail,.-hop_tail
        .p2align 4
        .type over,@function
over:   push rbx
        call hop
        .size over,.-over
        .type over_tail,@function
over_tail:
        pop rbx
        ret
        .size over_tail,.-over_tail
        .section .note.GNU-stack,"",@progbits
