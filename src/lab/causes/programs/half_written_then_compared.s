# Only the low 16 bits of a register are written; a comparison and a conditional move look at some of them. The
# upper half never matters.
	.text
	.globl pick
	.type pick,@function
pick:                           # unsigned short pick(a, b)
	push	%r14
	movw	%di,%r14w
	mov	%r14d,%edx
	and	$15,%edx
	mov	%esi,%eax
	cmp	$7,%edx
	cmovb	%edx,%eax       # if ((a & 15) < 7) result = a & 15
	xor	%r14d,%eax
	pop	%r14
	ret
	.size pick,.-pick
	.section .note.GNU-stack,"",@progbits
