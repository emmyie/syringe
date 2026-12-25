# Two tables of 16 bytes, one right behind the other. The index into the first is the low byte of a masked
# number with a flag OR'ed into it, so it is at most 15: nothing has to be warned about.
	.text
	.globl look
	.type look,@function
look:                           # int look(unsigned a, unsigned b): first[(a & 15) | (b == 0)]
	xor	%eax,%eax
	test	%esi,%esi
	sete	%al
	and	$15,%edi
	or	%edi,%eax
	movzbl	%al,%ecx
	movzbl	first(%rcx),%eax
	ret
	.size look,.-look
	.section .data.first,"aw"
	.balign 16
	.globl first
	.type first,@object
first:	.byte	1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16
	.size first,.-first
	.section .data.second,"aw"
	.globl second
	.type second,@object
second:	.byte	7,0,0,0,0,0,0,0,0,0,0,0,0,0,0,0
	.size second,.-second
	.section .note.GNU-stack,"",@progbits
