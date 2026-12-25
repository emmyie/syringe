# The index waits in a stack slot over a loop; after the reload the range check reads the low half and the jump
# uses the whole register.
	.text
	.globl step
	.type step,@function
step:
	ret
	.size step,.-step
	.globl route
	.type route,@function
route:                          # route(value, rounds)
	sub	$24,%rsp
	mov	%edi,%eax
	and	$7,%eax
	mov	%rax,(%rsp)
	mov	%rsi,8(%rsp)
.Ltop:
	call	step
	decq	8(%rsp)
	jg	.Ltop
	mov	(%rsp),%rsi
	cmp	$6,%esi
	ja	.Ldef
	jmp	*.Ltab(,%rsi,8)
.L0:	mov	$2,%eax
	jmp	.Lout
.L1:	mov	$6,%eax
	jmp	.Lout
.L2:	mov	$10,%eax
	jmp	.Lout
.L3:	mov	$14,%eax
	jmp	.Lout
.L4:	mov	$18,%eax
	jmp	.Lout
.L5:	mov	$22,%eax
	jmp	.Lout
.L6:	mov	$26,%eax
	jmp	.Lout
.Ldef:	mov	$99,%eax
.Lout:	add	$24,%rsp
	ret
	.size route,.-route
	.section .rodata
	.align 8
.Ltab:	.quad .L0,.L1,.L2,.L3,.L4,.L5,.L6
	.section .note.GNU-stack,"",@progbits
