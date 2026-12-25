// Each function cuts an index to three bits, lets it wait in a stack slot and jumps through a table of eight with no
// check. In "kept" nothing else can reach the slot; in the others something can, so the index is not known. Nothing
// here is run.
        .intel_syntax noprefix
        .text

        .macro begin name
        .p2align 4
        .globl \name
        .type \name,@function
\name:
        sub rsp, 24
        mov eax, edi
        and eax, 7
        mov [rsp+4], eax
        .endm

        // Two ways meet in front of the jump, so that what is known there has to come over from before.
        .macro dispatch name
        test edx, edx
        je 8f
        nop
8:      mov eax, [rsp+4]
        jmp [\name\()_table+rax*8]
\name\()_0: mov eax, 10
        jmp 9f
\name\()_1: mov eax, 11
        jmp 9f
\name\()_2: mov eax, 12
        jmp 9f
\name\()_3: mov eax, 13
        jmp 9f
\name\()_4: mov eax, 14
        jmp 9f
\name\()_5: mov eax, 15
        jmp 9f
\name\()_6: mov eax, 16
        jmp 9f
\name\()_7: mov eax, 17
9:      add rsp, 24
        ret
        .size \name,.-\name
        .section .rodata
        .p2align 3
\name\()_table:
        .quad \name\()_0, \name\()_1, \name\()_2, \name\()_3, \name\()_4, \name\()_5, \name\()_6, \name\()_7
        .text
        .endm

        .globl other
        .type other,@function
other:  ret
        .size other,.-other

// A call that is given something else, and a store to memory at a fixed place.
        begin kept
        lea rdi, [rip+where]
        mov [rip+where], rsi
        call other
        dispatch kept

// The slot's address goes to a call.
        begin given
        lea rdi, [rsp+4]
        call other
        dispatch given

// The slot's address goes to a call in the register that a function inside a function gets it in.
        begin chained
        lea r10, [rsp+4]
        call other
        dispatch chained

// The address given is of a place behind the slot: from there the slot is reached too, if both are parts of one
// thing.
        begin behind
        lea rdi, [rsp+8]
        call other
        dispatch behind

// The slot's address is put in memory.
        begin noted
        lea rax, [rsp+4]
        mov [rip+where], rax
        xor eax, eax
        call other
        dispatch noted

// A store at a distance in the frame that is not a fixed one.
        begin indexed
        mov byte ptr [rsp+rsi], 9
        dispatch indexed

// The address on one way only, and a store through whatever it is.
        begin either
        lea rcx, [rip+where]
        test esi, esi
        je 1f
        lea rcx, [rsp+4]
1:      mov dword ptr [rcx], 100
        dispatch either

// Below the stack pointer, where the called one keeps its own things.
        .p2align 4
        .globl below
        .type below,@function
below:  sub rsp, 24
        mov eax, edi
        and eax, 7
        mov [rsp-12], eax
        call other
        test edx, edx
        je 8f
        nop
8:      mov eax, [rsp-12]
        jmp [below_table+rax*8]
below_0: mov eax, 10
        jmp 9f
below_1: mov eax, 11
9:      add rsp, 24
        ret
        .size below,.-below
        .section .rodata
        .p2align 3
below_table:
        .quad below_0, below_1, below_0, below_1, below_0, below_1, below_0, below_1
        .text

// One byte of the slot is written over.
        begin over
        mov [rsp+5], sil
        dispatch over

// A block of memory is filled over the slot.
        begin filled
        mov r8, rsi
        lea rdi, [rsp]
        mov ecx, 8
        mov al, 1
        rep stosb
        dispatch filled

        .p2align 4
        .globl main
        .type main,@function
main:   xor eax, eax
        ret
        .size main,.-main
        .bss
        .globl where
        .p2align 3
where:  .zero 8
        .section .note.GNU-stack,"",@progbits
