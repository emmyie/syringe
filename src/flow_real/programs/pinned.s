# Jumps through tables that one rule alone answers rightly: each function is read wrongly, or not at all, without it.

	.text

# The bytes above the one that is read are 0 since before the loop. Only so does the check of that byte say which
# entry of the table is taken.
	.globl cleared
	.type cleared,@function
cleared:
	xor %ecx,%ecx
	xor %eax,%eax
.Lcleared_next:
	mov (%rdi),%cl
	add $1,%rdi
	cmp $2,%cl
	ja .Lcleared_done
	jmp *.Lcleared_table(,%rcx,8)
.Lcleared0:
	add $1,%eax
	jmp .Lcleared_next
.Lcleared1:
	add $2,%eax
	jmp .Lcleared_next
.Lcleared2:
	add $3,%eax
	jmp .Lcleared_next
.Lcleared_done:
	ret
	.size cleared, . - cleared

# The number is checked in its slot, and one byte of the slot is written over before it is read back. The check then
# says nothing, and the table is only as long as what follows it shows.
	.globl patched
	.type patched,@function
patched:
	sub $24,%rsp
	mov %rdi,8(%rsp)
	cmpq $2,8(%rsp)
	ja .Lpatched_done
	movb %sil,9(%rsp)
	mov 8(%rsp),%rax
	jmp *.Lpatched_table(,%rax,8)
.Lpatched0:
	mov $10,%eax
	jmp .Lpatched_out
.Lpatched1:
	mov $11,%eax
	jmp .Lpatched_out
.Lpatched2:
	mov $12,%eax
	jmp .Lpatched_out
.Lpatched_done:
	mov $0,%eax
.Lpatched_out:
	add $24,%rsp
	ret
	.size patched, . - patched

# On one way the checked number is gone at the jump, and only what was worked out from it is left.
	.globl moved_on
	.type moved_on,@function
moved_on:
	cmp $2,%rdi
	ja .Lmoved_done
	test %rsi,%rsi
	je .Lmoved_other
	lea 8(%rdi),%rax
	jmp .Lmoved_jump
.Lmoved_other:
	lea 8(%rdi),%rax
	xor %edi,%edi
.Lmoved_jump:
	jmp *.Lmoved_table-64(,%rax,8)
.Lmoved0:
	mov $10,%eax
	ret
.Lmoved1:
	mov $11,%eax
	ret
.Lmoved2:
	mov $12,%eax
	ret
.Lmoved_done:
	mov $0,%eax
	ret
	.size moved_on, . - moved_on

# Nothing bounds the index, and the table has more entries than are looked for. It is not taken to end where the
# looking did.
	.globl endless
	.type endless,@function
endless:
	mov (%rdi),%rax
	jmp *.Lendless_table(,%rax,8)
.Lendless0:
	mov $10,%eax
	ret
.Lendless1:
	mov $11,%eax
	ret
	.size endless, . - endless

# A loop between "if it is 6" and the jump, which checks nothing again. The index is 6 there only as long as nothing
# in the loop writes it.

	.globl held
	.type held,@function
held:
	and $7,%esi
	xor %eax,%eax
	cmp $6,%esi
	jne .Lheld_other
.Lheld_loop:
	add $1,%eax
	cmp %edi,%eax
	jne .Lheld_loop
.Lheld_jump:
	jmp *.Lheld_table(,%rsi,8)
.Lheld_other:
	cmp $5,%esi
	jbe .Lheld_jump
	ret
.Lheld_0:
	mov $10,%eax
	ret
.Lheld_1:
	mov $11,%eax
	ret
.Lheld_2:
	mov $12,%eax
	ret
.Lheld_3:
	mov $13,%eax
	ret
.Lheld_4:
	mov $14,%eax
	ret
.Lheld_5:
	mov $15,%eax
	ret
.Lheld_6:
	mov $16,%eax
	ret
	.size held, . - held

# The same, but the loop writes the index.

	.globl rewritten
	.type rewritten,@function
rewritten:
	and $7,%esi
	xor %eax,%eax
	cmp $6,%esi
	jne .Lrewritten_other
.Lrewritten_loop:
	add $1,%eax
	add $1,%esi
	and $7,%esi
	cmp %edi,%eax
	jne .Lrewritten_loop
.Lrewritten_jump:
	jmp *.Lrewritten_table(,%rsi,8)
.Lrewritten_other:
	cmp $5,%esi
	jbe .Lrewritten_jump
	ret
.Lrewritten_0:
	mov $10,%eax
	ret
.Lrewritten_1:
	mov $11,%eax
	ret
.Lrewritten_2:
	mov $12,%eax
	ret
.Lrewritten_3:
	mov $13,%eax
	ret
.Lrewritten_4:
	mov $14,%eax
	ret
.Lrewritten_5:
	mov $15,%eax
	ret
.Lrewritten_6:
	mov $16,%eax
	ret
	.size rewritten, . - rewritten

# The register is written between the comparison and the branch.

	.globl swapped
	.type swapped,@function
swapped:
	and $7,%esi
	and $7,%edx
	xor %eax,%eax
	cmp $6,%esi
	mov %edx,%esi
	jne .Lswapped_other
.Lswapped_loop:
	add $1,%eax
	cmp %edi,%eax
	jne .Lswapped_loop
.Lswapped_jump:
	jmp *.Lswapped_table(,%rsi,8)
.Lswapped_other:
	cmp $5,%esi
	jbe .Lswapped_jump
	ret
.Lswapped_0:
	mov $10,%eax
	ret
.Lswapped_1:
	mov $11,%eax
	ret
.Lswapped_2:
	mov $12,%eax
	ret
.Lswapped_3:
	mov $13,%eax
	ret
.Lswapped_4:
	mov $14,%eax
	ret
.Lswapped_5:
	mov $15,%eax
	ret
.Lswapped_6:
	mov $16,%eax
	ret
	.size swapped, . - swapped

# Only the lower half is compared, and nothing is known of the upper. The other way checks the whole.

	.globl halved
	.type halved,@function
halved:
	mov %rdx,%rsi
	xor %eax,%eax
	cmp $6,%esi
	jne .Lhalved_other
.Lhalved_loop:
	add $1,%eax
	cmp %edi,%eax
	jne .Lhalved_loop
.Lhalved_jump:
	jmp *.Lhalved_table(,%rsi,8)
.Lhalved_other:
	cmp $5,%rsi
	jbe .Lhalved_jump
	ret
.Lhalved_0:
	mov $10,%eax
	ret
.Lhalved_1:
	mov $11,%eax
	ret
.Lhalved_2:
	mov $12,%eax
	ret
.Lhalved_3:
	mov $13,%eax
	ret
.Lhalved_4:
	mov $14,%eax
	ret
.Lhalved_5:
	mov $15,%eax
	ret
.Lhalved_6:
	mov $16,%eax
	ret
	.size halved, . - halved

# The index waits on the stack as a number of 16 bits while a call runs that is given an address in the frame. Its
# width says how many values it has, not where the table ends.
	.globl narrow
	.type narrow,@function
narrow:
	sub $24,%rsp
	and $7,%edi
	mov %di,10(%rsp)
	lea 1(%rsp),%rdi
	call .Lstamp
	movzwl 10(%rsp),%eax
	add $24,%rsp
	jmp *.Lnarrow_table(,%rax,8)
.Lnarrow0:
	mov $10,%eax
	ret
.Lnarrow1:
	mov $11,%eax
	ret
.Lnarrow2:
	mov $12,%eax
	ret
	.size narrow, . - narrow
.Lstamp:
	movb $1,(%rdi)
	ret

	.globl main
	.type main,@function
main:
	lea .Lbehind(%rip),%rax
	lea .Lafter_narrow(%rip),%rdx
	lea .Llast(%rip),%rcx
	xor %eax,%eax
	ret
	.size main, . - main

	.section .rodata
	.align 8
.Lcleared_table:
	.quad .Lcleared0, .Lcleared1, .Lcleared2
.Lpatched_table:
	.quad .Lpatched0, .Lpatched1, .Lpatched2
.Lmoved_table:
	.quad .Lmoved0, .Lmoved1, .Lmoved2
.Lheld_table:
	.quad .Lheld_0, .Lheld_1, .Lheld_2, .Lheld_3, .Lheld_4, .Lheld_5, .Lheld_6
	.quad 0
.Lrewritten_table:
	.quad .Lrewritten_0, .Lrewritten_1, .Lrewritten_2, .Lrewritten_3, .Lrewritten_4, .Lrewritten_5, .Lrewritten_6
	.quad 0
.Lswapped_table:
	.quad .Lswapped_0, .Lswapped_1, .Lswapped_2, .Lswapped_3, .Lswapped_4, .Lswapped_5, .Lswapped_6
	.quad 0
.Lhalved_table:
	.quad .Lhalved_0, .Lhalved_1, .Lhalved_2, .Lhalved_3, .Lhalved_4, .Lhalved_5, .Lhalved_6
	.quad 0
.Lnarrow_table:
	.quad .Lnarrow0, .Lnarrow1, .Lnarrow2
.Lafter_narrow:
	.quad 0
.Lendless_table:
	.rept 600
	.quad .Lendless0, .Lendless1
	.endr
.Lbehind:
	.quad 0
.Llast:
	.quad 0

	.section .note.GNU-stack,"",@progbits
