# As switch_checked_copy.s, but the range check reads the copy in a stack slot.
	.text
	.globl route
	.type route,@function
route:                          # route(value, rounds): sum of rounds
	push	%rbx
	sub	$16,%rsp
	mov	%edi,%ebx
	and	$7,%ebx
	mov	%ebx,%ecx       # one copy of the index
	mov	%ebx,12(%rsp)   # another, in a slot
	xor	%eax,%eax
.Ltop:
	cmpl	$5,12(%rsp)       # the check is on the slot ...
	ja	.Lnext
	jmp	*.Ltab(,%rcx,8) # ... the jump uses the other
.L0:	add	$1,%eax; jmp .Lnext
.L1:	add	$3,%eax; jmp .Lnext
.L2:	add	$5,%eax; jmp .Lnext
.L3:	add	$7,%eax; jmp .Lnext
.L4:	add	$9,%eax; jmp .Lnext
.L5:	add	$11,%eax
.Lnext:
	dec	%esi
	jne	.Ltop
	add	$16,%rsp
	pop	%rbx
	ret
	.size route,.-route
	.section .rodata
	.align 8
.Ltab:	.quad .L0,.L1,.L2,.L3,.L4,.L5
	.section .note.GNU-stack,"",@progbits
