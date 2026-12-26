# A byte variable lives in a register that the function saves. The compiler sets only its low byte: the bytes above
# are whatever was there, here the caller's on one way and another number on the other. All eight bytes go to the
# stack, where the frame stays memory because an address in it is handed to a call. Only the low byte is read back.
        .text
        .globl  hoard
        .type   hoard, @function
# unsigned hoard(unsigned way, unsigned add)
hoard:
        pushq   %r15
        subq    $48, %rsp
        testl   $1, %edi
        jz      1f
        movl    %esi, %r15d
1:      movb    $0x60, %r15b
        addb    %sil, %r15b
        movq    %r15, 8(%rsp)
        leaq    1(%rsp), %rdi
        call    mark
        movzbl  8(%rsp), %eax
        addq    $48, %rsp
        popq    %r15
        ret
        .size   hoard, .-hoard
        .section .note.GNU-stack,"",@progbits
