# After a call, 16 bits are written into a register that the call changed, the whole register waits in a stack
# slot, and only 16 bits are read back. What the call left is never used.
	.text
	.globl keep
	.type keep,@function
keep:                               # short keep(signed char x)
	push	%rbx
	sub	$32,%rsp
	mov	%edi,%ebx
	lea	16(%rsp),%rdi
	call	time            # library: may overwrite rdx, keeps the frame in memory
	movsbw	%bl,%dx             # low 16 bits only
	mov	%edx,4(%rsp)        # spill of the whole register
	lea	16(%rsp),%rdi
	call	time            # library: may overwrite rdx, keeps the frame in memory
	movswl	4(%rsp),%eax
	add	$32,%rsp
	pop	%rbx
	ret
	.size keep,.-keep
	.section .note.GNU-stack,"",@progbits
