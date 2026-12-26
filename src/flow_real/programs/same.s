# A check of one copy of a number and a jump by another. Each function is built and nothing here is run.
	.text
	.type nothing,@function
nothing:
	ret
	.size nothing, . - nothing

# Two slots are given one register, which then changes.
	.globl slots
	.type slots,@function
slots:
	sub $0x88,%rsp
	mov %edi,%eax
	mov %eax,0x38(%rsp)
	mov %rax,0x20(%rsp)
	xor %eax,%eax
1:
	dec %esi
	jg 1b
	cmpl $2,0x38(%rsp)
	ja .Lslotsout
	mov 0x20(%rsp),%rax
	jmp *.Lslots_table(,%rax,8)
.Lslots0:
	mov $10,%eax
	jmp .Lslotsend
.Lslots1:
	mov $11,%eax
	jmp .Lslotsend
.Lslots2:
	mov $12,%eax
	jmp .Lslotsend
.Lslotsout:
	mov $9,%eax
.Lslotsend:
	add $0x88,%rsp
	ret
	.size slots, . - slots

# The same is computed twice from the same number.
	.globl twins
	.type twins,@function
twins:
	sub $0x88,%rsp
	mov %edi,%eax
	mov %edi,%r10d
	add $1,%eax
	add $1,%r10d
1:
	dec %esi
	jg 1b
	cmp $2,%r10d
	ja .Ltwinsout
	jmp *.Ltwins_table(,%rax,8)
.Ltwins0:
	mov $10,%eax
	jmp .Ltwinsend
.Ltwins1:
	mov $11,%eax
	jmp .Ltwinsend
.Ltwins2:
	mov $12,%eax
	jmp .Ltwinsend
.Ltwinsout:
	mov $9,%eax
.Ltwinsend:
	add $0x88,%rsp
	ret
	.size twins, . - twins

# Two registers that the call keeps.
	.globl kept
	.type kept,@function
kept:
	sub $0x88,%rsp
	mov %edi,%ebx
	mov %rbx,%r12
	call nothing
1:
	dec %ebp
	jg 1b
	cmp $2,%rbx
	ja .Lkeptout
	mov %r12,%rax
	jmp *.Lkept_table(,%rax,8)
.Lkept0:
	mov $10,%eax
	jmp .Lkeptend
.Lkept1:
	mov $11,%eax
	jmp .Lkeptend
.Lkept2:
	mov $12,%eax
	jmp .Lkeptend
.Lkeptout:
	mov $9,%eax
.Lkeptend:
	add $0x88,%rsp
	ret
	.size kept, . - kept

# One of the slots is written again.
	.globl slot_rewritten
	.type slot_rewritten,@function
slot_rewritten:
	sub $0x88,%rsp
	mov %edi,%eax
	mov %eax,0x38(%rsp)
	mov %rax,0x20(%rsp)
	mov %esi,0x38(%rsp)
1:
	dec %esi
	jg 1b
	cmpl $2,0x38(%rsp)
	ja .Lslot_rewrittenout
	mov 0x20(%rsp),%rax
	jmp *.Lslot_rewritten_table(,%rax,8)
.Lslot_rewritten0:
	mov $10,%eax
	jmp .Lslot_rewrittenend
.Lslot_rewritten1:
	mov $11,%eax
	jmp .Lslot_rewrittenend
.Lslot_rewritten2:
	mov $12,%eax
	jmp .Lslot_rewrittenend
.Lslot_rewrittenout:
	mov $9,%eax
.Lslot_rewrittenend:
	add $0x88,%rsp
	ret
	.size slot_rewritten, . - slot_rewritten

# The slot of 32 bits holds only the lower half of what the other holds.
	.globl wider
	.type wider,@function
wider:
	sub $0x88,%rsp
	mov %rdi,%rax
	mov %eax,0x38(%rsp)
	mov %rax,0x20(%rsp)
	xor %eax,%eax
1:
	dec %esi
	jg 1b
	cmpl $2,0x38(%rsp)
	ja .Lwiderout
	mov 0x20(%rsp),%rax
	jmp *.Lwider_table(,%rax,8)
.Lwider0:
	mov $10,%eax
	jmp .Lwiderend
.Lwider1:
	mov $11,%eax
	jmp .Lwiderend
.Lwider2:
	mov $12,%eax
	jmp .Lwiderend
.Lwiderout:
	mov $9,%eax
.Lwiderend:
	add $0x88,%rsp
	ret
	.size wider, . - wider

# On one of the two ways the slots are given different numbers.
	.globl one_way
	.type one_way,@function
one_way:
	sub $0x88,%rsp
	mov %edi,%eax
	mov %rax,0x20(%rsp)
	test %esi,%esi
	je 2f
	mov %edx,%eax
2:
	mov %rax,0x38(%rsp)
	xor %eax,%eax
1:
	dec %esi
	jg 1b
	cmpq $2,0x38(%rsp)
	ja .Lone_wayout
	mov 0x20(%rsp),%rax
	jmp *.Lone_way_table(,%rax,8)
.Lone_way0:
	mov $10,%eax
	jmp .Lone_wayend
.Lone_way1:
	mov $11,%eax
	jmp .Lone_wayend
.Lone_way2:
	mov $12,%eax
	jmp .Lone_wayend
.Lone_wayout:
	mov $9,%eax
.Lone_wayend:
	add $0x88,%rsp
	ret
	.size one_way, . - one_way

# The check is of the number that one copy holds half of; the jump is by a copy of that copy.
	.globl half
	.type half,@function
half:
	sub $0x88,%rsp
	mov %edi,%r10d
	mov %r10,%rax
1:
	dec %esi
	jg 1b
	cmp $2,%edi
	ja .Lhalfout
	jmp *.Lhalf_table(,%rax,8)
.Lhalf0:
	mov $10,%eax
	jmp .Lhalfend
.Lhalf1:
	mov $11,%eax
	jmp .Lhalfend
.Lhalf2:
	mov $12,%eax
	jmp .Lhalfend
.Lhalfout:
	mov $9,%eax
.Lhalfend:
	add $0x88,%rsp
	ret
	.size half, . - half

# A copy of a register that holds half of another.
	.globl copied
	.type copied,@function
copied:
	sub $0x88,%rsp
	mov %edi,%eax
	mov %rax,%r10
1:
	dec %esi
	jg 1b
	cmp $2,%r10
	ja .Lcopiedout
	jmp *.Lcopied_table(,%rax,8)
.Lcopied0:
	mov $10,%eax
	jmp .Lcopiedend
.Lcopied1:
	mov $11,%eax
	jmp .Lcopiedend
.Lcopied2:
	mov $12,%eax
	jmp .Lcopiedend
.Lcopiedout:
	mov $9,%eax
.Lcopiedend:
	add $0x88,%rsp
	ret
	.size copied, . - copied

# The low byte of one copy is written afterwards.
	.globl partly
	.type partly,@function
partly:
	sub $0x88,%rsp
	mov %edi,%eax
	mov %rax,%r10
	mov %sil,%r10b
1:
	dec %esi
	jg 1b
	cmp $2,%r10
	ja .Lpartlyout
	jmp *.Lpartly_table(,%rax,8)
.Lpartly0:
	mov $10,%eax
	jmp .Lpartlyend
.Lpartly1:
	mov $11,%eax
	jmp .Lpartlyend
.Lpartly2:
	mov $12,%eax
	jmp .Lpartlyend
.Lpartlyout:
	mov $9,%eax
.Lpartlyend:
	add $0x88,%rsp
	ret
	.size partly, . - partly

# Different numbers added.
	.globl other_number
	.type other_number,@function
other_number:
	sub $0x88,%rsp
	mov %edi,%eax
	mov %edi,%r10d
	add $1,%eax
	add $2,%r10d
1:
	dec %esi
	jg 1b
	cmp $2,%r10d
	ja .Lother_numberout
	jmp *.Lother_number_table(,%rax,8)
.Lother_number0:
	mov $10,%eax
	jmp .Lother_numberend
.Lother_number1:
	mov $11,%eax
	jmp .Lother_numberend
.Lother_number2:
	mov $12,%eax
	jmp .Lother_numberend
.Lother_numberout:
	mov $9,%eax
.Lother_numberend:
	add $0x88,%rsp
	ret
	.size other_number, . - other_number

# The same added in 32 and in 64 bits: they differ where the first wraps round.
	.globl other_width
	.type other_width,@function
other_width:
	sub $0x88,%rsp
	mov %edi,%eax
	mov %edi,%r10d
	add $1,%rax
	add $1,%r10d
1:
	dec %esi
	jg 1b
	cmp $2,%r10d
	ja .Lother_widthout
	jmp *.Lother_width_table(,%rax,8)
.Lother_width0:
	mov $10,%eax
	jmp .Lother_widthend
.Lother_width1:
	mov $11,%eax
	jmp .Lother_widthend
.Lother_width2:
	mov $12,%eax
	jmp .Lother_widthend
.Lother_widthout:
	mov $9,%eax
.Lother_widthend:
	add $0x88,%rsp
	ret
	.size other_width, . - other_width

# The call does not keep one of the registers.
	.globl lost
	.type lost,@function
lost:
	sub $0x88,%rsp
	mov %edi,%ebx
	mov %rbx,%rax
	call nothing
1:
	dec %ebp
	jg 1b
	cmp $2,%rbx
	ja .Llostout
	jmp *.Llost_table(,%rax,8)
.Llost0:
	mov $10,%eax
	jmp .Llostend
.Llost1:
	mov $11,%eax
	jmp .Llostend
.Llost2:
	mov $12,%eax
	jmp .Llostend
.Llostout:
	mov $9,%eax
.Llostend:
	add $0x88,%rsp
	ret
	.size lost, . - lost

# On one way the register is rewritten into its low byte, where the number is then found before it is masked.
	.globl ways
	.type ways,@function
ways:
	mov %edi,%ebx
	cmp $3,%esi
	jl 1f
	xor %ebx,%ebx
	cmp $5,%esi
	setge %bl
1:
	mov %ebx,%eax
	and $3,%eax
	jmp *.Lways_table(,%rax,8)
.Lways0:
	mov $10,%eax
	ret
.Lways1:
	mov $11,%eax
	ret
.Lways2:
	mov $12,%eax
	ret
.Lways3:
	mov $13,%eax
	ret
	.size ways, . - ways

	.globl main
	.type main,@function
main:
	xor %eax,%eax
	ret
	.size main, . - main

	.section .rodata
	.align 8
.Lslots_table:
	.quad .Lslots0, .Lslots1, .Lslots2
.Ltwins_table:
	.quad .Ltwins0, .Ltwins1, .Ltwins2
.Lkept_table:
	.quad .Lkept0, .Lkept1, .Lkept2
.Lslot_rewritten_table:
	.quad .Lslot_rewritten0, .Lslot_rewritten1, .Lslot_rewritten2
.Lwider_table:
	.quad .Lwider0, .Lwider1, .Lwider2
.Lone_way_table:
	.quad .Lone_way0, .Lone_way1, .Lone_way2
.Lcopied_table:
	.quad .Lcopied0, .Lcopied1, .Lcopied2
.Lhalf_table:
	.quad .Lhalf0, .Lhalf1, .Lhalf2
.Lways_table:
	.quad .Lways0, .Lways1, .Lways2, .Lways3
.Lpartly_table:
	.quad .Lpartly0, .Lpartly1, .Lpartly2
.Lother_number_table:
	.quad .Lother_number0, .Lother_number1, .Lother_number2
.Lother_width_table:
	.quad .Lother_width0, .Lother_width1, .Lother_width2
.Llost_table:
	.quad .Llost0, .Llost1, .Llost2
	.section .note.GNU-stack,"",@progbits
