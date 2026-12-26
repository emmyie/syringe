# The address of a local array goes to one call. Later a loop calls a function, and after it the switch index is
# read back from the slot behind the array, already masked. The engine lets the call write that slot, so the
# bound is lost. C does not let a callee reach one object through the address of another.
	.text
	.globl choose
	.type choose,@function
choose:
	sub	$0x58,%rsp
	and	$7,%edi
	mov	%rdi,0x40(%rsp)
	movl	$1,0(%rsp)
	lea	0(%rsp),%rdi
	call	touch
	movl	$3,0x50(%rsp)
1:	mov	$0,%rdi
	call	touch
	decl	0x50(%rsp)
	jne	1b
	mov	0x40(%rsp),%rcx
	mov	%ecx,%eax
	jmp	*.Ltab(,%rax,8)
.Lc0:	mov	$11,%eax
	jmp	.Lend
.Lc1:	mov	$22,%eax
	jmp	.Lend
.Lc2:	mov	$33,%eax
	jmp	.Lend
.Lc3:	mov	$44,%eax
	jmp	.Lend
.Lc4:	mov	$55,%eax
	jmp	.Lend
.Lc5:	mov	$66,%eax
	jmp	.Lend
.Lc6:	mov	$77,%eax
	jmp	.Lend
.Lc7:	mov	$88,%eax
	jmp	.Lend
.Lend:
	add	0(%rsp),%eax
	add	$0x58,%rsp
	ret
	.size choose,.-choose
	.section .rodata
	.align 8
.Ltab:	.quad .Lc0, .Lc1, .Lc2, .Lc3, .Lc4, .Lc5, .Lc6, .Lc7
	.section .note.GNU-stack,"",@progbits
