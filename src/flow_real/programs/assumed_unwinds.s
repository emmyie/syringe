// As stops_c of assumed_callers.s, in a program that has tables for the unwinder: what lies behind a call may be
// where it goes on, so the callers show nothing for sure. Nothing here is run.
        .intel_syntax noprefix
        .text
        .macro begin name
        .p2align 4
        .globl \name
        .type \name,@function
\name:
        .endm
        .macro end name
        .size \name,.-\name
        .endm
        .macro losing name, callee
        begin \name
        sub rsp, 8
        call \callee
        add eax, 100
        add rsp, 8
        ret
        end \name
        .endm

        begin stops_c
        call rdi
        end stops_c
        .globl stops_c_tail
        .type stops_c_tail,@function
stops_c_tail:
        ret
        end stops_c_tail
        losing c_one, stops_c
        losing c_two, stops_c

// Two callers with nothing behind the call do not speak for a third that has code there, though for what.
        .macro bare name, callee
        begin \name
        sub rsp, 8
        call \callee
        end \name
        .endm

        begin stops_e
        call rdi
        end stops_e
        .globl stops_e_tail
        .type stops_e_tail,@function
stops_e_tail:
        ret
        end stops_e_tail
        bare e_one, stops_e
        bare e_two, stops_e
        losing e_three, stops_e

        begin main
        xor eax, eax
        ret
        end main
        .section .gcc_except_table,"a",@progbits
        .byte 0
        .section .note.GNU-stack,"",@progbits
