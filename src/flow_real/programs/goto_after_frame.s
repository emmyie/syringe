// A goto to a label of the function itself, chosen before a loop, kept over its calls and jumped to after the saved
// registers are given back. The labels stand only in the code.
        .intel_syntax noprefix
        .text
        .globl tick, pick, main
        .p2align 4
        .type tick,@function
tick:   ret
        .size tick,.-tick
        .p2align 4
        .type pick,@function
pick:   push rbx
        push r12
        push r13
        mov r12d, esi
        test edi, edi
        je 2f
        lea rbx, [rip+.La]
        jmp 3f
2:      lea rbx, [rip+.Lb]
3:      call tick
        dec r12d
        jg 3b
        mov rax, rbx
        pop r13
        pop r12
        pop rbx
        jmp rax
.La:    mov eax, 11
        ret
.Lb:    mov eax, 22
        ret
        .size pick,.-pick
        .p2align 4
        .type main,@function
main:   push rbx
        mov edi, 1
        mov esi, 3
        call pick
        mov ebx, eax
        xor edi, edi
        mov esi, 3
        call pick
        add eax, ebx
        pop rbx
        ret
        .size main,.-main
        .section .note.GNU-stack,"",@progbits
