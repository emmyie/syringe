// What is taken for a quotient is one bit from the middle of a product, so x - q * 3 can be far above 2. pick(6)
// takes the entry 6 of the table and returns 13.
        .intel_syntax noprefix
        .text
        .globl pick, main
        .p2align 4
        .type pick,@function
pick:   movzx eax, dil
        mov edx, eax
        imul eax, eax, 10923
        movzx eax, ah
        shr al, 7
        movzx eax, al
        lea eax, [rax+rax*2]
        sub dl, al
        movzx edx, dl
        lea rcx, [rip+table]
        movsxd rax, dword ptr [rcx+rdx*4]
        add rax, rcx
        jmp rax
.L0:    mov eax, 10
        ret
.L1:    mov eax, 11
        ret
.L2:    mov eax, 12
        ret
.L3:    mov eax, 13
        ret
        .size pick,.-pick
        .p2align 4
        .type main,@function
main:   sub rsp, 8
        mov edi, 6
        call pick
        add rsp, 8
        ret
        .size main,.-main
        .section .rodata
        .p2align 2
table:  .long .L0-table, .L1-table, .L2-table
        .rept 253
        .long .L3-table
        .endr
        .section .note.GNU-stack,"",@progbits
