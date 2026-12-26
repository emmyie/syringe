# As switch_copies_in_two_slots, but the switch stands in a loop: from the second round on the register holds
# something else. Nothing is masked here, so it is refused with no bound on the table index.
	.text
	.globl choose
	.type choose,@function
choose:
	sub	$0x88,%rsp
	xor	%r8d,%r8d
	mov	%edi,%ecx
	mov	%ecx,0x38(%rsp)
	mov	%ecx,%eax
	mov	%rax,0x60(%rsp)
.Ltop:
	cmpl	$7,0x38(%rsp)
	ja	.Ldef
	mov	0x60(%rsp),%rax
	jmp	*.Ltab(,%rax,8)
.Lc0:	add	$11,%r8d
	jmp	.Lnext
.Lc1:	add	$22,%r8d
	jmp	.Lnext
.Lc2:	add	$33,%r8d
	jmp	.Lnext
.Lc3:	add	$44,%r8d
	jmp	.Lnext
.Lc4:	add	$55,%r8d
	jmp	.Lnext
.Lc5:	add	$66,%r8d
	jmp	.Lnext
.Lc6:	add	$77,%r8d
	jmp	.Lnext
.Lc7:	add	$88,%r8d
	jmp	.Lnext
.Ldef:	add	$99,%r8d
.Lnext:
	dec	%esi
	jg	.Ltop
	mov	%r8d,%eax
	add	$0x88,%rsp
	ret
	.size choose,.-choose
	.section .rodata
	.align 8
.Ltab:	.quad .Lc0, .Lc1, .Lc2, .Lc3, .Lc4, .Lc5, .Lc6, .Lc7
	.section .note.GNU-stack,"",@progbits
