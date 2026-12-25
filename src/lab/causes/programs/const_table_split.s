# One constant table is read from two numbers one byte apart. It must stay one table: a second array of one
# byte, indexed up to 14, gives wrong numbers.
	.text
	.globl total
	.type total,@function
total:                          # total(n): sum of tab[0 .. (n&15)-1], from the top
	xor	%eax,%eax
	and	$15,%edi
	je	2f
	movzbl	tab-1(%rdi),%eax     # first round, peeled off
	cmp	$1,%edi
	je	2f
1:	movzbl	tab-2(%rdi),%ecx     # the other rounds
	add	%ecx,%eax
	dec	%rdi
	cmp	$1,%rdi
	jne	1b
2:	ret
	.size total,.-total
	.section .rodata
	.balign 16
	.byte	0,0,0,0,0,0,0,0,0,0,0,0,0,0,200,100
tab:	.byte	1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16
	.section .note.GNU-stack,"",@progbits
