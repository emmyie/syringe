# The index counts how many of four flags are set, and the table is read with no check. Each way round a test raises
# it by one or not: what bounds it is the sum, which has to be followed through every join.
	.text
	.globl route
	.type route,@function
route:
	xor	%eax,%eax
	test	$1,%edi
	je	1f
	inc	%rax
1:	test	$2,%edi
	je	2f
	inc	%rax
2:	test	$4,%edi
	je	3f
	inc	%rax
3:	test	$8,%edi
	je	4f
	inc	%rax
4:	jmp	*.Ltable(,%rax,8)
.L0:	mov	$10,%eax
	ret
.L1:	mov	$11,%eax
	ret
.L2:	mov	$12,%eax
	ret
.L3:	mov	$13,%eax
	ret
.L4:	mov	$14,%eax
	ret
	.size route,.-route
	.section .rodata
	.align 8
.Ltable:	.quad	.L0, .L1, .L2, .L3, .L4
	.section .note.GNU-stack,"",@progbits
