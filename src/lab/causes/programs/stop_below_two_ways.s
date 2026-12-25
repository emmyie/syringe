# A downward loop whose two arms each step the pointer and compare it with a stop value below the table, then
# meet again. The stop value must not be written from the neighbouring array.
	.text
	.globl count
	.type count,@function
count:                          # count(byte, mode)
	xor	%eax,%eax
	mov	$table,%edx
1:	cmp	%dil,0xc(%rdx)
	sete	%cl
	movzbl	%cl,%ecx
	test	%esi,%esi
	je	3f
	sub	$4,%rdx             # one arm ...
	add	%ecx,%eax
	cmp	$table-16,%rdx
	je	2f
	jmp	4f
3:	sub	$4,%rdx             # ... and the other
	lea	(%rax,%rcx,2),%eax
	cmp	$table-16,%rdx
	je	2f
4:	movzwl	before+6(%rip),%r8d # where they meet
	add	%r8d,%eax
	jmp	1b
2:	ret
	.size count,.-count
# A section each, so that the test can place the two arrays apart.
	.section .bss.before,"aw",@nobits
	.balign 32
	.globl before
	.type before,@object
	.size before,32
before:	.zero 32
	.section .bss.table,"aw",@nobits
	.balign 32
	.globl table
	.type table,@object
	.size table,64
table:	.zero 64
	.section .note.GNU-stack,"",@progbits
