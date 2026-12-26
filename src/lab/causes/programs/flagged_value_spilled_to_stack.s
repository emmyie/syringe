# GCC moves a store out of a loop: the value stays in a register and a flag says whether the loop set it. Without
# a set flag the register is read by nothing that counts.
# Here the register is put away on the stack before the loop, in a frame whose address a function is given.
	.text
	.globl look
	.type look, @function
look:
	xor %ecx, %ecx
	xor %eax, %eax
	sub $88, %rsp
	mov %r10, 72(%rsp)
	push %rdi
	push %rsi
	lea 16(%rsp), %rdi
	call touch
	pop %rsi
	pop %rdi
	xor %ecx, %ecx
	xor %eax, %eax
1:	cmp %rdi, %rax
	jge 3f
	cmp %rsi, %rax
	jle 2f
	mov %rax, %r10
	mov $1, %ecx
2:	add $1, %rax
	jmp 1b
3:
	test %cl, %cl
	je 4f
	mov %r10, 72(%rsp)
	mov 72(%rsp), %r10
	mov %r10, newest(%rip)
4:	add $88, %rsp
	ret
	.size look, .-look
	.section .note.GNU-stack,"",@progbits
