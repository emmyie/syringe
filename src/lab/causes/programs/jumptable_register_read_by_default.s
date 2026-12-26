# The register that holds the entry of a jump table is read by the default case, which only the range check
# leads to. The switch gets a default edge from the jump itself as well, so the address of the table arrives
# there as a number: refused "constants without a name ... used as a number". clang -fpie writes this shape.
	.text
	.globl choose
	.type choose,@function
choose:
	mov	%rsi,%rax		# rax: a number that only the default case reads
	cmp	$3,%edi
	ja	9f
	mov	%edi,%edi
	lea	offsets(%rip),%rcx
	movslq	(%rcx,%rdi,4),%rax	# rax is used up by the jump
	add	%rcx,%rax
	jmp	*%rax
1:	mov	$10,%eax
	ret
2:	mov	$20,%eax
	ret
3:	mov	$30,%eax
	ret
4:	mov	$40,%eax
	ret
9:	imul	$3,%rax,%rax
	ret
	.size choose,.-choose
	.section .rodata
	.align 4
offsets:	.long	1b-offsets, 2b-offsets, 3b-offsets, 4b-offsets
	.section .note.GNU-stack,"",@progbits
