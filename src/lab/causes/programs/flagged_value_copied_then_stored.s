# GCC moves a store out of a loop: the value stays in a register and a flag says whether the loop set it. Without
# a set flag the register is read by nothing that counts.
# Here the flag chooses between two values, and the store comes after the two ways have met.
	.text
	.globl look
	.type look, @function
look:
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
	mov newest(%rip), %rdx
	test %cl, %cl
	je 4f
	mov %r10, %rdx
4:	mov %rdx, newest(%rip)
	ret
	.size look, .-look
	.section .note.GNU-stack,"",@progbits
