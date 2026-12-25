# The called function writes into its caller's frame, where a seventh argument would lie: no address is passed. The
# caller then dispatches on what it finds there, which is not what it put there. Only hand-written code does this.
	.text
	.globl poke
	.type poke,@function
poke:
	movl	$2,12(%rsp)
	ret
	.size poke,.-poke
	.globl route
	.type route,@function
route:
	sub	$24,%rsp
	movq	$0,(%rsp)
	and	$1,%edi
	mov	%edi,4(%rsp)
	call	poke
	mov	4(%rsp),%eax
	jmp	*.Ltab(,%rax,8)
.L0:	mov	$10,%eax
	jmp	.Lout
.L1:	mov	$11,%eax
	jmp	.Lout
.L2:	mov	$12,%eax
.Lout:	add	$24,%rsp
	ret
	.size route,.-route
	.section .rodata
	.align 8
.Ltab:	.quad .L0,.L1,.L2
	.section .note.GNU-stack,"",@progbits
