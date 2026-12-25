# The range check reads one copy of the index and the table jump uses another, both in registers. Not seeing
# that they are equal allows too many cases.
	.text
	.globl route
	.type route,@function
route:                          # route(value, rounds): sum of rounds
	push	%rbx
	mov	%edi,%ebx
	and	$7,%ebx
	mov	%ebx,%ecx       # second copy of the index
	xor	%eax,%eax
.Ltop:
	mov	%ebx,%edx
	cmp	$5,%edx         # the check is on one copy ...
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
	pop	%rbx
	ret
	.size route,.-route
	.section .rodata
	.align 8
.Ltab:	.quad .L0,.L1,.L2,.L3,.L4,.L5
	.section .note.GNU-stack,"",@progbits
