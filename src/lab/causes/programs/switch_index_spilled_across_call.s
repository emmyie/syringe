# One way takes the index of the jump from a mask, another keeps it on the stack across a call. The frame has an
# array that is written at an index, so the slot stays memory, and no bound is found for what comes back from it.
	.text
	.globl choose
	.type choose, @function
choose:
	sub $56, %rsp
	mov %rsi, %rax
	and $3, %eax
	movl $1, 16(%rsp,%rax,4)
	test %edi, %edi
	je 1f
	mov %esi, %r8d
	and $7, %r8d
	jmp J
1:	mov $5, %r8d
	mov %r8d, 8(%rsp)
	call tick
	mov 8(%rsp), %r8d
J:	jmp *.Ltab(,%r8,8)
.L0:	mov $3, %eax
	jmp E
.L1:	mov $10, %eax
	jmp E
.L2:	mov $17, %eax
	jmp E
.L3:	mov $24, %eax
	jmp E
.L4:	mov $31, %eax
	jmp E
.L5:	mov $38, %eax
	jmp E
.L6:	mov $45, %eax
	jmp E
.L7:	mov $52, %eax
	jmp E
E:	add $56, %rsp
	ret
	.size choose, .-choose
	.section .rodata
	.align 8
.Ltab:	.quad .L0, .L1, .L2, .L3, .L4, .L5, .L6, .L7
	.section .note.GNU-stack,"",@progbits
