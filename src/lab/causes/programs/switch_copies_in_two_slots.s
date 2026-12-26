# One number is kept in two stack slots, of 32 and of 64 bits. The range check reads the one, the jump takes the
# other. A loop between them rewrites the register that both were stored from, and with it the engine forgets
# that the slots are equal: refused, the index leads out of the table.
	.text
	.globl choose
	.type choose,@function
choose:
	sub	$0x88,%rsp
	mov	%edi,%eax
	and	$7,%eax
	mov	%eax,0x38(%rsp)
	mov	%rax,0x20(%rsp)
1:	and	$0xf,%eax
	dec	%esi
	jg	1b
	cmpl	$5,0x38(%rsp)
	ja	.Ldef
	mov	0x20(%rsp),%rax
	jmp	*.Ltab(,%rax,8)
.Lc0:	mov	$11,%eax
	jmp	.Lend
.Lc1:	mov	$22,%eax
	jmp	.Lend
.Lc2:	mov	$33,%eax
	jmp	.Lend
.Lc3:	mov	$44,%eax
	jmp	.Lend
.Lc4:	mov	$55,%eax
	jmp	.Lend
.Lc5:	mov	$66,%eax
	jmp	.Lend
.Ldef:	mov	$99,%eax
.Lend:
	add	$0x88,%rsp
	ret
	.size choose,.-choose
	.section .rodata
	.align 8
.Ltab:	.quad .Lc0, .Lc1, .Lc2, .Lc3, .Lc4, .Lc5
	.section .note.GNU-stack,"",@progbits
