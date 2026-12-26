# A first switch range-checks a register. On one way afterwards the register is rewritten by xor and a setcc
# into its low byte, and then a second switch takes it, masked. Refused: the index is not in one place on every
# way to the jump.
	.text
	.globl choose
	.type choose,@function
choose:
	push	%rbx
	mov	%edi,%ebx
	mov	%ebx,%ecx
	cmp	$4,%ecx
	ja	.LX
	jmp	*.Lone(,%rcx,8)
.LB:	mov	$77,%eax
	jmp	.Lend
.LX:
	cmp	$3,%esi
	jl	.Ljoin
	xor	%ebx,%ebx
	cmp	$5,%esi
	setge	%bl
.Ljoin:
	mov	%ebx,%eax
	and	$7,%eax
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
.Lc6:	mov	$77,%eax
	jmp	.Lend
.Lc7:	mov	$88,%eax
	jmp	.Lend
.Lend:
	pop	%rbx
	ret
	.size choose,.-choose
	.section .rodata
	.align 8
.Lone:	.quad .LB, .LB, .LX, .LB, .LB
.Ltab:	.quad .Lc0, .Lc1, .Lc2, .Lc3, .Lc4, .Lc5, .Lc6, .Lc7
	.section .note.GNU-stack,"",@progbits
