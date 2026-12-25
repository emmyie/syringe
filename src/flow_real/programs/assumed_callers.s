// Functions that call through a pointer and have another function right behind the call, and callers that show
// different things of them. Nothing here is run.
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
        .macro through name
        begin \name
        call rdi
        end \name
        begin_close \name\()_tail
        .endm
        // Without alignment: straight behind the call.
        .macro begin_close name
        .globl \name
        .type \name,@function
\name:
        mov eax, 7
        ret
        end \name
        .endm
        // Nothing behind the call.
        .macro bare name, callee
        begin \name
        sub rsp, 8
        lea rdi, [rip+nop_cb]
        call \callee
        end \name
        .endm
        // Code behind the call that only a return from it leads to.
        .macro losing name, callee
        begin \name
        sub rsp, 8
        lea rdi, [rip+nop_cb]
        call \callee
        add eax, 100
        add rsp, 8
        ret
        end \name
        .endm
        // Code behind the call that a table leads to.
        .macro table name, callee
        begin \name
        sub rsp, 8
        cmp esi, 2
        ja 9f
        mov edx, esi
        lea rax, [rip+\name\()_cases]
        movsxd rdx, dword ptr [rax+rdx*4]
        add rdx, rax
        jmp rdx
1:      lea rdi, [rip+nop_cb]
        call \callee
2:      mov eax, 1
        add rsp, 8
        ret
3:      mov eax, 2
        add rsp, 8
        ret
9:      xor eax, eax
        add rsp, 8
        ret
        .section .rodata
        .p2align 2
\name\()_cases:
        .long 1b-\name\()_cases, 2b-\name\()_cases, 3b-\name\()_cases
        .text
        end \name
        .endm

        begin nop_cb
        ret
        end nop_cb

// Two callers with nothing behind the call, one that jumps past it, and none that loses anything.
        through stops_a
        bare a_one, stops_a
        begin a_two
        sub rsp, 8
        call stops_a
        ud2
        // Behind the trap stands more, which a return from the call would not reach either.
        mov eax, 3
        ret
        end a_two
        begin a_past
        sub rsp, 8
        test esi, esi
        je 1f
        lea rdi, [rip+nop_cb]
        call stops_a
1:      add rsp, 8
        ret
        end a_past

// One caller says nothing.
        through stops_b
        bare b_one, stops_b

// Two callers have code behind the call: it probably comes back.
        through stops_c
        losing c_one, stops_c
        losing c_two, stops_c

// Only one has, beside two that have nothing there.
        through stops_d
        losing d_one, stops_d
        bare d_two, stops_d
        bare d_three, stops_d

// The code behind the call is a case of a switch: no jump written out leads there, and it is not lost.
        through stops_f
        table f_one, stops_f
        table f_two, stops_f

// One caller is one, however often it calls: with code behind both calls it does not make the callee come back.
        through stops_h
        begin h_one
        sub rsp, 8
        test esi, esi
        je 1f
        lea rdi, [rip+nop_cb]
        call stops_h
        add eax, 100
        add rsp, 8
        ret
1:      lea rdi, [rip+nop_cb]
        call stops_h
        add eax, 200
        add rsp, 8
        ret
        end h_one

// Nor, with nothing behind them, is it enough to show that the callee never does.
        through stops_i
        begin i_one
        sub rsp, 8
        test esi, esi
        je 1f
        lea rdi, [rip+nop_cb]
        call stops_i
        ud2
1:      lea rdi, [rip+nop_cb]
        call stops_i
        ud2
        end i_one

        begin main
        xor eax, eax
        ret
        end main
        .section .note.GNU-stack,"",@progbits
