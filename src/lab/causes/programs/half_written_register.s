# Only the low 16 bits of a register are written; all 32 are read later, but only bits that cannot depend on the
# unwritten half are used.
	.text
	.globl mix
	.type mix,@function
mix:                            # mix(a, b, n)
	push	%r14
	movw	%di,%r14w
	mov	%edx,%ecx
	mov	%esi,%eax
	or	%r14d,%eax
	shl	%cl,%eax
	movzwl	%ax,%eax
	pop	%r14
	ret
	.size mix,.-mix
	.section .note.GNU-stack,"",@progbits
