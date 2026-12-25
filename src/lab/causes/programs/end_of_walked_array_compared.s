# A pointer kept in the frame walks an array and is compared with its end. The end belongs to the array that is
# walked: nothing has to be warned about.
	.text
	.globl total
	.type total,@function
total:                          # int total(void): sum of walked[0..15]
	push	%rbp
	mov	%rsp,%rbp
	sub	$48,%rsp
	lea	-32(%rbp),%rdi
	call	sink
	movl	$0,-36(%rbp)
	movq	$walked,-8(%rbp)
	jmp	2f
1:	mov	-8(%rbp),%rax
	movzbl	(%rax),%eax
	add	%eax,-36(%rbp)
	addq	$1,-8(%rbp)
2:	mov	$walked+16,%eax
	cmp	%rax,-8(%rbp)
	jne	1b
	mov	-36(%rbp),%eax
	leave
	ret
	.size total,.-total
	.section .data.walked,"aw"
	.balign 32
	.globl walked
	.type walked,@object
walked:	.byte	1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16
	.size walked,.-walked
	.zero	16
	.section .note.GNU-stack,"",@progbits
