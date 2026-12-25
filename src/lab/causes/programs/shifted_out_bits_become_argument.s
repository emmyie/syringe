# A register nobody has set goes into the low half of a value and is shifted out again. It is not an argument.
	.text
	.globl widen
	.type widen,@function
widen:                          # int widen(short x)
	mov	%dx,%cx         # nobody has set dx
	mov	%di,%ax
	shl	$16,%eax
	mov	%cx,%ax
	sar	$16,%eax        # dx is gone again
	ret
	.size widen,.-widen
	.section .note.GNU-stack,"",@progbits
