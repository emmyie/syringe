# Jumps through tables whose index nothing checks and nothing bounds but its width: 16 bits. Where such a table ends
# is taken from what follows it, and each function is read wrongly, or not at all, without one rule about that.

	.text

# One entry, and the next table begins right behind it. Cut to that one entry it is still a switch: every number but 0
# goes the way of no entry.
	.globl single
	.type single,@function
single:
	movzwl %di,%eax
	jmp *.Lsingle_table(,%rax,8)
.Lsingle0:
	mov $10,%eax
	ret
	.size single, . - single

# Three entries, then a number that is no address of code. The next thing referred to is the next table, behind it.
	.globl far
	.type far,@function
far:
	movzwl %di,%eax
	jmp *.Lfar_table(,%rax,8)
.Lfar0:
	mov $10,%eax
	ret
.Lfar1:
	mov $11,%eax
	ret
.Lfar2:
	mov $12,%eax
	ret
	.size far, . - far

# Twenty entries, two by two in the other order.
	.globl paired
	.type paired,@function
paired:
	movzwl %di,%eax
	xor $1,%eax
	jmp *.Lpaired_table(,%rax,8)
.Lpaired0:
	mov $10,%eax
	ret
.Lpaired1:
	mov $11,%eax
	ret
	.size paired, . - paired

# The numbers -2 to 1. Those from 0 up read their entries from the middle of the table, where the calculation begins.
	.globl behind
	.type behind,@function
behind:
	movswq %di,%rax
	jmp *.Lbehind_table+16(,%rax,8)
.Lbehind0:
	mov $10,%eax
	ret
.Lbehind1:
	mov $11,%eax
	ret
.Lbehind2:
	mov $12,%eax
	ret
.Lbehind3:
	mov $13,%eax
	ret
	.size behind, . - behind

# The numbers -2 to 2: the load reaches into the table, where the entries of the numbers from 0 up are, and what is
# loaded counts from its start. With the calculation entering elsewhere the number is not all that says which entry.
	.globl offset
	.type offset,@function
offset:
	movswq %di,%rax
	lea .Loffset_table(%rip),%rdx
	movslq 8(%rdx,%rax,4),%rax
	add %rdx,%rax
	jmp *%rax
.Loffset0:
	mov $10,%eax
	ret
.Loffset1:
	mov $11,%eax
	ret
.Loffset2:
	mov $12,%eax
	ret
	.size offset, . - offset

# The entry of x is (x & 1) * 4 + x / 2: that of 2 is no entry, and that of 4 lies in front of the one of 1.
	.globl shuffled
	.type shuffled,@function
shuffled:
	movzwl %di,%eax
	mov %eax,%ecx
	and $1,%ecx
	shr $1,%eax
	lea (%rax,%rcx,4),%eax
	jmp *.Lshuffled_table(,%rax,8)
.Lshuffled0:
	mov $10,%eax
	ret
.Lshuffled1:
	mov $11,%eax
	ret
.Lshuffled2:
	mov $12,%eax
	ret
	.size shuffled, . - shuffled

# No size: the function ends where the next one begins. Its table is that of the next one.
	.globl foreign
	.type foreign,@function
foreign:
	movzwl %di,%eax
	jmp *.Lforeign_table(,%rax,8)

	.globl other
	.type other,@function
other:
	mov $1,%eax
.Lother0:
	mov $2,%eax
.Lother1:
	ret
	.size other, . - other

# Three entries, and behind them an address inside an instruction of the function.
	.globl middle
	.type middle,@function
middle:
	movzwl %di,%eax
	jmp *.Lmiddle_table(,%rax,8)
.Lmiddle0:
	mov $10,%eax
	ret
.Lmiddle1:
	mov $11,%eax
	ret
.Lmiddle2:
	mov $12,%eax
	ret
# Nothing leads here.
.Lmiddle_left:
	mov $13,%eax
	ret
	.size middle, . - middle

# Entries count from the start of the table. What stands in front of it is no entry, also where it reads as one.
	.globl relative
	.type relative,@function
relative:
	mov %edi,%eax
	lea .Lrelative_table(%rip),%rdx
	movslq (%rdx,%rax,4),%rax
	add %rdx,%rax
	jmp *%rax
.Lrelative0:
	mov $10,%eax
	ret
.Lrelative1:
	mov $11,%eax
	ret
.Lrelative2:
	mov $12,%eax
	ret
	.size relative, . - relative

# A byte has 256 values and the table has a place for each. One leads behind the end of the function: that value does
# not occur. Nothing has to be guessed about where the table ends.
	.globl whole
	.type whole,@function
whole:
	movzbl %dil,%eax
	jmp *.Lwhole_table(,%rax,8)
.Lwhole0:
	mov $10,%eax
	ret
.Lwhole1:
	mov $11,%eax
	ret
.Lwhole_end:
	.size whole, . - whole

	.globl main
	.type main,@function
main:
	lea .Lafter_foreign(%rip),%rdx
	xor %eax,%eax
	ret
	.size main, . - main

	.section .rodata
	.align 8
.Lsingle_table:
	.quad .Lsingle0
.Lfar_table:
	.quad .Lfar0, .Lfar1, .Lfar2
	.quad 0
.Lpaired_table:
	.rept 10
	.quad .Lpaired0, .Lpaired1
	.endr
	.quad 0
.Lbehind_table:
	.quad .Lbehind0, .Lbehind1, .Lbehind2, .Lbehind3
	.quad 0
.Loffset_table:
	.long .Loffset0 - .Loffset_table, .Loffset1 - .Loffset_table, .Loffset2 - .Loffset_table
	.long .Loffset0 - .Loffset_table, .Loffset1 - .Loffset_table
	.long 0
	.align 8
.Lshuffled_table:
	.quad .Lshuffled0, 0, .Lshuffled2, 0, .Lshuffled1
	.quad 0, 0, 0
.Lwhole_table:
	.quad .Lwhole0, .Lwhole1, .Lwhole_end
	.rept 253
	.quad .Lwhole0
	.endr
.Lforeign_table:
	.quad .Lother0, .Lother1
.Lafter_foreign:
	.quad 0
	.long .Lrelative0 - .Lrelative_table
.Lrelative_table:
	.long .Lrelative0 - .Lrelative_table, .Lrelative1 - .Lrelative_table, .Lrelative2 - .Lrelative_table
	.long 0
	.align 8
# Nothing refers to anything behind this one.
.Lmiddle_table:
	.quad .Lmiddle0, .Lmiddle1, .Lmiddle2
	.quad .Lmiddle_left + 1
	.quad 0

	.section .note.GNU-stack,"",@progbits
