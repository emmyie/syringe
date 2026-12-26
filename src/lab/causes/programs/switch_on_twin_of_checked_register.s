# The same number is masked separately into two registers. One is checked, the other jumps. With nothing
# between, or with a plain copy instead of the second mask, it is answered; with a loop between it is refused.
	.text
	.globl choose
	.type choose,@function
choose:
	mov	%edi,%r10d
	mov	%edi,%r11d
	and	$7,%r10d
	and	$7,%r11d
1:	dec	%esi
	jg	1b
	cmp	$5,%r11w
	ja	.Ldef
	jmp	*.Ltab(,%r10,8)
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
	ret
	.size choose,.-choose
	.section .rodata
	.align 8
.Ltab:	.quad .Lc0, .Lc1, .Lc2, .Lc3, .Lc4, .Lc5
	.section .note.GNU-stack,"",@progbits
