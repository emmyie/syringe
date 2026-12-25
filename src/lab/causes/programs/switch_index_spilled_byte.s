# A switch in a loop with no range check. On one way the index waits in a 1-byte stack slot over a call.
	.text
	.globl step
step:	ret
	.globl route
	.type route,@function
route:
	push	%rbx
	push	%rbp
	sub	$24,%rsp
	mov	%edi,%ebx
	mov	%rsi,8(%rsp)
	xor	%r12d,%r12d
	mov	%ebx,%edx
	and	$7,%edx
.Ltop:
	movzbl	%dl,%ebp
	jmp	*.Ltab(,%rbp,8)
.L0:	add	$2,%r12d
	jmp	.Lnext
.L1:	add	$6,%r12d
	jmp	.Lnext
.L2:	add	$10,%r12d
	jmp	.Lnext
.L3:	add	$14,%r12d
	jmp	.Lnext
.L4:	add	$18,%r12d
	jmp	.Lnext
.L5:	add	$22,%r12d
	jmp	.Lnext
.L6:	add	$26,%r12d
	jmp	.Lnext
.L7:	mov	%ebx,%edx
	and	$7,%edx
	mov	%dl,4(%rsp)
	call	step
	decq	8(%rsp)
	jle	.Lout
	movzbl	4(%rsp),%edx
	jmp	.Ltop
.Lnext:	inc	%ebx
	decq	8(%rsp)
	jle	.Lout
	mov	%ebx,%edx
	and	$7,%edx
	jmp	.Ltop
.Lout:	mov	%r12d,%eax
	add	$24,%rsp
	pop	%rbp
	pop	%rbx
	ret
	.size route,.-route
	.section .rodata
	.align 8
.Ltab:	.quad .L0,.L1,.L2,.L3,.L4,.L5,.L6,.L7
	.section .note.GNU-stack,"",@progbits
