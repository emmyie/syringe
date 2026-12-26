# The index is checked where it lies in memory, something is stored elsewhere, and the index is read again for the
# table. "route" reads it through a pointer it was given and stores into its frame; "stored" keeps it in a stack slot
# whose address others have, and stores through a pointer. "narrow" is "route" with a byte for an index, which on its
# own would have a table of 256. A compiler does this only where it knows the two apart.
	.text
	.globl put
	.type put,@function
put:	mov	%esi,(%rdi)
	ret
	.size put,.-put

	.globl route
	.type route,@function
route:
	sub	$24,%rsp
	cmpl	$2,4(%rdi)
	mov	%rsi,8(%rsp)
	ja	.Lr3
	mov	4(%rdi),%eax
	jmp	*.Lrt(,%rax,8)
.Lr0:	mov	$10,%eax
	jmp	.Lrout
.Lr1:	mov	$11,%eax
	jmp	.Lrout
.Lr2:	mov	$12,%eax
	jmp	.Lrout
.Lr3:	mov	$19,%eax
.Lrout:	add	$24,%rsp
	ret
	.size route,.-route

	.globl stored
	.type stored,@function
stored:
	push	%rbx
	sub	$16,%rsp
	mov	%rsi,%rbx
	mov	%edi,%esi
	lea	4(%rsp),%rdi
	call	put
	mov	(%rbx),%rbx
	cmpl	$2,4(%rsp)
	movl	$7,(%rbx)
	ja	.Ls3
	mov	4(%rsp),%eax
	jmp	*.Lst(,%rax,8)
.Ls0:	mov	$20,%eax
	jmp	.Lsout
.Ls1:	mov	$21,%eax
	jmp	.Lsout
.Ls2:	mov	$22,%eax
	jmp	.Lsout
.Ls3:	mov	$29,%eax
.Lsout:	add	$16,%rsp
	pop	%rbx
	ret
	.size stored,.-stored

	.globl narrow
	.type narrow,@function
narrow:
	sub	$24,%rsp
	cmpb	$2,4(%rdi)
	mov	%rsi,8(%rsp)
	ja	.Ln3
	movzbl	4(%rdi),%eax
	jmp	*.Lnt(,%rax,8)
.Ln0:	mov	$30,%eax
	jmp	.Lnout
.Ln1:	mov	$31,%eax
	jmp	.Lnout
.Ln2:	mov	$32,%eax
	jmp	.Lnout
.Ln3:	mov	$39,%eax
.Lnout:	add	$24,%rsp
	ret
	.size narrow,.-narrow

	.section .rodata
	.align 8
.Lrt:	.quad	.Lr0, .Lr1, .Lr2
.Lst:	.quad	.Ls0, .Ls1, .Ls2
.Lnt:	.quad	.Ln0, .Ln1, .Ln2
	.section .note.GNU-stack,"",@progbits
