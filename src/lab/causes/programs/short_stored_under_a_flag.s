# A loop copies a value into a register and sets a flag; the low 16 bits are stored only if the flag is set.
# With no pass through the loop the register still holds the caller's value, which is never used.
	.text
	.globl last
	.type last,@function
last:                           # void last(count, value)
	push	%r15
	xor	%edx,%edx
	mov	%edi,%eax
	test	%eax,%eax
	jle	2f
1:	mov	%esi,%r15d
	mov	$1,%edx
	dec	%eax
	jg	1b
2:	test	%dl,%dl
	je	3f
	mov	%r15w,cell(%rip)
3:	pop	%r15
	ret
	.size last,.-last
	.bss
	.globl cell
	.type cell,@object
	.size cell,2
cell:	.zero 2
	.section .note.GNU-stack,"",@progbits
