# The index of a jump table is "and 7", so there are eight entries and no range check. It waits on the stack as a
# 16-bit number while a call runs, and the frame stays memory because an address in it is handed to that call. So the
# range is only known if the call is shown to leave the slot alone. Nothing refers to what stands behind the table
# either, so nothing says where it ends, whatever the width of the slot. jump_index_of_16_bits_before_other_data is the
# same with a reference to what stands behind.
        .text
        .globl  pick
        .type   pick, @function
# long pick(long unused, long way)
pick:
        sub     $56, %rsp
        and     $7, %esi
        mov     %si, 10(%rsp)
        lea     1(%rsp), %rdi
        call    stamp
        movzwl  10(%rsp), %eax
        jmp     *.Ltab(,%rax,8)
.L0:    mov     $3, %eax
        jmp     .Lend
.L1:    mov     $10, %eax
        jmp     .Lend
.L2:    mov     $17, %eax
        jmp     .Lend
.L3:    mov     $24, %eax
        jmp     .Lend
.L4:    mov     $31, %eax
        jmp     .Lend
.L5:    mov     $38, %eax
        jmp     .Lend
.L6:    mov     $45, %eax
        jmp     .Lend
.L7:    mov     $52, %eax
.Lend:  add     $56, %rsp
        ret
        .size   pick, .-pick
        .section .rodata
        .align  8
.Ltab:  .quad   .L0, .L1, .L2, .L3, .L4, .L5, .L6, .L7
        .asciz  "the next thing"
        .section .stamp.GNU-stack,"",@progbits
