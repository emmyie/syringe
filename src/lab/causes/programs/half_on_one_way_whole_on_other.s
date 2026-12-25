# One way writes all of a register, the other only its low 16 bits, and the caller reads 16 bits of the result.
	.text
	.globl pick
	.type pick,@function
pick:                               # short pick(signed char x, int first, short y)
	test	%esi,%esi
	je	1f
	movsbw	%dil,%r11w          # low 16 bits only
	jmp	2f
1:	movswl	%dx,%r11d           # the whole register
2:	mov	%r11d,%eax
	ret
	.size pick,.-pick
	.section .note.GNU-stack,"",@progbits
