# A pointer walks down, unrolled twice; on one way it first moves one step below what the loop compares with.
# The number below the array must be written from the array.
	.text
	.globl first
	.type first,@function
first:                          # int first(unsigned n): h[0] if (n & 15) > 1
	xor	%eax,%eax
	and	$15,%edi
	cmp	$1,%edi
	jbe	3f
	lea	-2(%rdi),%edx
	lea	h(%rdx,%rdx),%rax
	and	$1,%edx
	jne	1f
	mov	%rax,%rdx
	sub	$2,%rax
	cmp	$h,%rdx
	je	2f
1:	lea	-2(%rax),%rdx
	sub	$4,%rax
	cmp	$h,%rdx
	jne	1b
2:	movzwl	h(%rip),%eax
3:	ret
	.size first,.-first
	.section .data.h,"aw"
	.balign 32
	.globl h
	.type h,@object
h:	.value	7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22
	.size h,.-h
	.section .note.GNU-stack,"",@progbits
