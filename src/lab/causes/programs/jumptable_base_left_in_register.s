# Position independent code keeps the address of the jump table in a register. A way of the switch writes only the
# low 16 bits of that register, and the function returns a short: the upper bits are whatever was there, here a
# part of the table's address, which nobody reads. The engine writes them as data of the program that nobody can
# link, since a jump table is no object.
	.text
	.globl choose
	.type choose, @function
choose:
	and $3, %edi
	lea .Ltab(%rip), %rdx
	movslq (%rdx,%rdi,4), %rax
	add %rdx, %rax
	jmp *%rax
.L0:	mov %si, %dx
	jmp .Lj
.L1:	mov $5, %dx
	jmp .Lj
.L2:	mov %si, %dx
	add $7, %dx
	jmp .Lj
.L3:	mov $9, %dx
.Lj:	mov %edx, %eax
	ret
	.size choose, .-choose
	.section .rodata
	.align 4
.Ltab:	.long .L0-.Ltab, .L1-.Ltab, .L2-.Ltab, .L3-.Ltab
	.section .note.GNU-stack,"",@progbits
