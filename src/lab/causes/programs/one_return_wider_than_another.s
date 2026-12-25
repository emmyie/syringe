# A function returns one byte. One return sets the whole register, the other adds a register of which only the
# low byte was written.
	.text
	.globl give
	.type give,@function
give:                           # signed char give(int x, int y, int other)
	test	%edx,%edx
	je	1f
	mov	$-2,%eax
	ret
1:	test	%edi,%edi
	sete	%r11b
	mov	%esi,%eax
	add	%r11d,%eax
	ret
	.size give,.-give
	.section .note.GNU-stack,"",@progbits
