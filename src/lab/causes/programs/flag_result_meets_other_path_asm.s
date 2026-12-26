# r9d says whether al was set. al is used only where it was, behind the test, but what is made of it meets the value
# of the other path afterwards. That is enough for the register's value from before the function to count as used.
        .text
        .globl  look
        .type   look, @function
# unsigned look(const unsigned *items /*rdi*/, unsigned n /*esi*/, int key /*edx*/)
look:
        movslq  %edx, %r10
        movl    $7, %edx
        xorl    %ecx, %ecx
        xorl    %r9d, %r9d
        testl   %esi, %esi
        je      .Lnone
.Ltop:
        testb   $64, (%rdi,%rcx,4)
        je      .Lplain
        cmpq    $100, %r10
        jle     .Lnext
        movzbl  factor(%rip), %eax
        movl    $1, %r9d
        mulb    (%rdi,%rcx,4)
        jmp     .Lnext
.Lplain:
        cmpb    $9, (%rdi,%rcx,4)
        movl    $1, %r9d
        setb    %al
.Lnext:
        addq    $1, %rcx
        cmpl    %esi, %ecx
        jb      .Ltop
        testb   %r9b, %r9b
        je      .Lnone
        movb    %al, mark(%rip)
        movzbl  %al, %eax
.Ljoin:
        ret
.Lnone:
        movl    %edx, %eax
        jmp     .Ljoin
        .size   look, .-look
        .section .note.GNU-stack,"",@progbits
