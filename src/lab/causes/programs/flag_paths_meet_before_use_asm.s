# The same shape written by hand: r9d says whether al was set. The use of al is where the two paths behind the test
# meet; on the path where the flag is clear, al has just been given a value.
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
.Luse:
        movzbl  %al, %eax
        ret
.Lnone:
        movl    %edx, %eax
        jmp     .Luse
        .size   look, .-look
        .section .note.GNU-stack,"",@progbits
