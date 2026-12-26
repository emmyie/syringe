# The index is made of one bit of each argument, at places that make it even. The entries for the odd numbers lead behind the last
# instruction, as a compiler fills what cannot happen; the padding there runs on into the next function.
	.text
	.globl choose
	.type choose, @function
choose:
	.cfi_startproc
	mov %edi, %eax
	and $1, %eax
	mov %esi, %edx
	and $1, %edx
	shl $2, %eax
	lea (%rax,%rdx,2), %eax
	jmp *.Ltab(,%rax,8)
.L0:	mov %rsi, %rax
	add $3, %rax
	add $1, %rax
	ret
.L2:	lea (%rsi,%rsi,2), %rax
	ret
.L4:	mov %rsi, %rax
	neg %rax
	ret
.L6:	lea 100(%rsi), %rax
	ret
.Lnever:
	.cfi_endproc
	.size choose, .-choose
	.p2align 4
	.globl after_choose
	.type after_choose, @function
after_choose:
	.cfi_startproc
	mov $7, %eax
	ret
	.cfi_endproc
	.size after_choose, .-after_choose
	.section .rodata
	.align 8
.Ltab:	.quad .L0, .Lnever, .L2, .Lnever, .L4, .Lnever, .L6
	.section .note.GNU-stack,"",@progbits
