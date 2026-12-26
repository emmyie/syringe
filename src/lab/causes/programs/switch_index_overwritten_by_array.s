# The index is kept in the frame, and an array below it, written at a masked index, reaches as far as that
# slot: what is read back may be another number. Once all in one block, once with the store so many blocks before
# the jump that no way back reaches it.
	.text
	.globl straight
	.type straight, @function
straight:
	.cfi_startproc
	sub $56, %rsp
	.cfi_adjust_cfa_offset 56
	mov $5, %r8d
	mov %r8d, 8(%rsp)
	mov %rdi, %rax
	and $3, %eax
	mov %esi, %edx
	and $7, %edx
	mov %edx, (%rsp,%rax,4)
	mov 8(%rsp), %r8d
	jmp *.Stab(,%r8,8)
.S0:	mov $3, %eax
	jmp .SE
.S1:	mov $10, %eax
	jmp .SE
.S2:	mov $17, %eax
	jmp .SE
.S3:	mov $24, %eax
	jmp .SE
.S4:	mov $31, %eax
	jmp .SE
.S5:	mov $38, %eax
	jmp .SE
.S6:	mov $45, %eax
	jmp .SE
.S7:	mov $52, %eax
	jmp .SE
.SE:	add $56, %rsp
	.cfi_adjust_cfa_offset -56
	ret
	.cfi_endproc
	.size straight, .-straight
	.section .rodata
	.align 8
.Stab:	.quad .S0, .S1, .S2, .S3, .S4, .S5, .S6, .S7
	.text
	.globl far
	.type far, @function
far:
	.cfi_startproc
	sub $56, %rsp
	.cfi_adjust_cfa_offset 56
	mov %rdi, %rax
	and $3, %eax
	mov %eax, 8(%rsp)
	mov %rdi, %rax
	shr $2, %rax
	and $3, %eax
	mov %esi, %edx
	and $7, %edx
	mov %edx, (%rsp,%rax,4)
	cmp $100, %esi
	je 3f
	cmp $101, %esi
	je 3f
	cmp $102, %esi
	je 3f
	cmp $103, %esi
	je 3f
	cmp $104, %esi
	je 3f
	cmp $105, %esi
	je 3f
	cmp $106, %esi
	je 3f
	cmp $107, %esi
	je 3f
	cmp $108, %esi
	je 3f
	cmp $109, %esi
	je 3f
	cmp $110, %esi
	je 3f
	cmp $111, %esi
	je 3f
	cmp $112, %esi
	je 3f
	cmp $113, %esi
	je 3f
	cmp $114, %esi
	je 3f
	cmp $115, %esi
	je 3f
	cmp $116, %esi
	je 3f
	cmp $117, %esi
	je 3f
	cmp $118, %esi
	je 3f
	cmp $119, %esi
	je 3f
	cmp $120, %esi
	je 3f
	cmp $121, %esi
	je 3f
	cmp $122, %esi
	je 3f
	cmp $123, %esi
	je 3f
	cmp $124, %esi
	je 3f
	cmp $125, %esi
	je 3f
	cmp $126, %esi
	je 3f
	cmp $127, %esi
	je 3f
	cmp $128, %esi
	je 3f
	cmp $129, %esi
	je 3f
	cmp $130, %esi
	je 3f
	cmp $131, %esi
	je 3f
	cmp $132, %esi
	je 3f
	cmp $133, %esi
	je 3f
	cmp $134, %esi
	je 3f
	cmp $135, %esi
	je 3f
	cmp $136, %esi
	je 3f
	cmp $137, %esi
	je 3f
	cmp $138, %esi
	je 3f
	cmp $139, %esi
	je 3f
	cmp $140, %esi
	je 3f
	cmp $141, %esi
	je 3f
	cmp $142, %esi
	je 3f
	cmp $143, %esi
	je 3f
	cmp $144, %esi
	je 3f
	cmp $145, %esi
	je 3f
	cmp $146, %esi
	je 3f
	cmp $147, %esi
	je 3f
	cmp $148, %esi
	je 3f
	cmp $149, %esi
	je 3f
	cmp $150, %esi
	je 3f
	cmp $151, %esi
	je 3f
	cmp $152, %esi
	je 3f
	cmp $153, %esi
	je 3f
	cmp $154, %esi
	je 3f
	cmp $155, %esi
	je 3f
	cmp $156, %esi
	je 3f
	cmp $157, %esi
	je 3f
	cmp $158, %esi
	je 3f
	cmp $159, %esi
	je 3f
	mov 8(%rsp), %r8d
	jmp *.Ltab(,%r8,8)
.L0:	mov $3, %eax
	jmp .LE
.L1:	mov $10, %eax
	jmp .LE
.L2:	mov $17, %eax
	jmp .LE
.L3:	mov $24, %eax
	jmp .LE
.L4:	mov $31, %eax
	jmp .LE
.L5:	mov $38, %eax
	jmp .LE
.L6:	mov $45, %eax
	jmp .LE
.L7:	mov $52, %eax
	jmp .LE
3:	mov $99, %eax
.LE:	add $56, %rsp
	.cfi_adjust_cfa_offset -56
	ret
	.cfi_endproc
	.size far, .-far
	.section .rodata
	.align 8
.Ltab:	.quad .L0, .L1, .L2, .L3, .L4, .L5, .L6, .L7
	.text
	.section .note.GNU-stack,"",@progbits
