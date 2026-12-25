# half() returns 16 bits and leaves the rest of the register as it was. The caller masks the result and builds a
# full pointer, which must not be cut to 16 bits.
	.text
	.globl half
	.type half,@function
half:                           # unsigned short half(unsigned short a)
	movw	%di,%ax
	ret
	.size half,.-half
	.globl locate
	.type locate,@function
locate:                         # int *locate(unsigned short a)
	push	%rax
	call	half
	and	$0xf,%eax               # clears bits 4..31: they are now all set
	lea	slots(,%rax,4),%rax
	pop	%rcx
	ret
	.size locate,.-locate
	.section .note.GNU-stack,"",@progbits
