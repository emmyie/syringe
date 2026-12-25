# A 16-bit value is written into a register, the whole register waits in a stack slot over a call, and only 16
# bits are read back.
	.text
	.globl keep
	.type keep,@function
keep:                               # short keep(signed char x, long y)
	sub	$40,%rsp
	movsbw	%dil,%r11w          # writes the low 16 bits only
	mov	%r11d,4(%rsp)       # spill of the whole register
	mov	%rsi,16(%rsp)
	lea	16(%rsp),%rdi
	call	touch               # may overwrite r11: hence the spill
	movswl	4(%rsp),%eax        # only 16 bits come back
	add	$40,%rsp
	ret
	.size keep,.-keep
	.section .note.GNU-stack,"",@progbits
