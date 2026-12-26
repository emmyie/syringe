# GCC moves a store out of a loop: the value stays in a register and a flag says whether the loop set it. Without
# a set flag the register is read by nothing that counts.
# Here a second way leads to the store under the flag, one on which the register was just set.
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
	test %cl, %cl
	jne 4f
	test %rsi, %rsi
	jns 5f
	test %rdi, %rdi
	jle 5f
	lea -1(%rdi), %r10
4:	mov %r10, newest(%rip)
5:
	ret
	.size look, .-look
	.section .note.GNU-stack,"",@progbits
