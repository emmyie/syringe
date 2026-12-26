# A pointer walks down an array and stops one element before start - 8, an address that lies in the variable in
# front. Each path through the loop steps and tests the pointer itself and the two meet again before the loop head.
# The end address keeps the name of the variable in front: &shelf[119] instead of &tiles[0] - 9. Nothing is warned.
# gcc -O2 -fpie writes exactly this shape, when it splits a loop on a test that does not change.
	.text
	.globl stride
	.type stride,@function
stride:
	push	%rbx
	push	%rbp
	push	%r12
	lea	tiles(%rip),%rbx
	mov	%edi,%ebp
	xor	%r12d,%r12d
1:	test	$1,%ebp
	jz	2f
	mov	%r12d,%edi
	call	report
	sub	$1,%rbx
	lea	tiles-9(%rip),%rax
	cmp	%rbx,%rax
	je	3f
	add	$1,%r12d
	jmp	4f
2:	mov	%ebx,%edi
	lea	tiles-8(%rip),%rax
	sub	%eax,%edi
	call	report
	sub	$1,%rbx
	lea	tiles-9(%rip),%rax
	cmp	%rbx,%rax
	je	3f
4:	shr	$1,%ebp
	jmp	1b
3:	mov	%ebp,%eax
	pop	%r12
	pop	%rbp
	pop	%rbx
	ret
	.size stride,.-stride
	.section .bss.shelf,"aw",@nobits
	.align 32
	.globl shelf
	.type shelf,@object
shelf:	.zero	128
	.size shelf,128
	.section .bss.tiles,"aw",@nobits
	.align 32
	.globl tiles
	.type tiles,@object
tiles:	.zero	16
	.size tiles,16
	.section .report.GNU-stack,"",@progbits
