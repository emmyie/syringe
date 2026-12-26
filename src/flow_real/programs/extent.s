# Where the check of an index or the end of a table is only told by what lies around: each function is built and
# nothing here is run. A table that nothing else follows is told apart by what the program refers to behind it.
	.text

	.globl matching
	.type matching,@function
matching:
	cmpl $2,4(%rdi)
	mov %rsi,(%rdx)
	ja .Lmatchingout
	mov 4(%rdi),%eax
	jmp *.Lmatching_table(,%rax,8)
.Lmatching0:
	mov $10,%eax
	ret
.Lmatching1:
	mov $11,%eax
	ret
.Lmatching2:
	mov $12,%eax
	ret
.Lmatchingout:
	mov $9,%eax
	ret
	.size matching, . - matching

	.globl padded
	.type padded,@function
padded:
	cmpl $2,4(%rdi)
	mov %rsi,(%rdx)
	ja .Lpaddedout
	mov 4(%rdi),%eax
	jmp *.Lpadded_table(,%rax,8)
.Lpadded0:
	mov $10,%eax
	ret
.Lpadded1:
	mov $11,%eax
	ret
.Lpadded2:
	mov $12,%eax
	ret
.Lpaddedout:
	mov $9,%eax
	ret
	.size padded, . - padded

# The check says two entries, the table has three: the store may have changed the index.
	.globl longer
	.type longer,@function
longer:
	cmpl $1,4(%rdi)
	mov %rsi,(%rdx)
	ja .Llongerout
	mov 4(%rdi),%eax
	jmp *.Llonger_table(,%rax,8)
.Llonger0:
	mov $10,%eax
	ret
.Llonger1:
	mov $11,%eax
	ret
.Llonger2:
	mov $12,%eax
	ret
.Llongerout:
	mov $9,%eax
	ret
	.size longer, . - longer

# The store goes to the very place that was checked.
	.globl overwritten
	.type overwritten,@function
overwritten:
	cmpl $2,4(%rdi)
	mov %esi,4(%rdi)
	ja .Loverwrittenout
	mov 4(%rdi),%eax
	jmp *.Loverwritten_table(,%rax,8)
.Loverwritten0:
	mov $10,%eax
	ret
.Loverwritten1:
	mov $11,%eax
	ret
.Loverwritten2:
	mov $12,%eax
	ret
.Loverwrittenout:
	mov $9,%eax
	ret
	.size overwritten, . - overwritten

# On one way the number was not found there but put there, and a store elsewhere may have changed it since.
	.globl rewritten
	.type rewritten,@function
rewritten:
	test %rsi,%rsi
	je 1f
	movl $1,4(%rdi)
	jmp 2f
1:
	cmpl $2,4(%rdi)
	ja .Lrewrittenout
2:
	mov %rsi,(%rdx)
	mov 4(%rdi),%eax
	jmp *.Lrewritten_table(,%rax,8)
.Lrewritten0:
	mov $10,%eax
	ret
.Lrewritten1:
	mov $11,%eax
	ret
.Lrewritten2:
	mov $12,%eax
	ret
.Lrewrittenout:
	mov $9,%eax
	ret
	.size rewritten, . - rewritten

# A byte with no check at all: three entries, and behind them something that the program refers to.
	.globl byte
	.type byte,@function
byte:
	movzbl (%rdi),%eax
	jmp *.Lbyte_table(,%rax,8)
.Lbyte0:
	mov $10,%eax
	ret
.Lbyte1:
	mov $11,%eax
	ret
.Lbyte2:
	mov $12,%eax
	ret
	.size byte, . - byte

# The same with nothing referred to behind the table.
	.globl lone
	.type lone,@function
lone:
	movzbl (%rdi),%eax
	jmp *.Llone_table(,%rax,8)
.Llone0:
	mov $10,%eax
	ret
.Llone1:
	mov $11,%eax
	ret
.Llone2:
	mov $12,%eax
	ret
	.size lone, . - lone

# The same, where what stands behind the table is referred to only by a pointer in the data.
	.globl pointed
	.type pointed,@function
pointed:
	movzbl (%rdi),%eax
	jmp *.Lpointed_table(,%rax,8)
.Lpointed0:
	mov $10,%eax
	ret
.Lpointed1:
	mov $11,%eax
	ret
.Lpointed2:
	mov $12,%eax
	ret
	.size pointed, . - pointed

# A mask leaves four values and the table has all four: a branch in front that lets all of them through does not
# say where others would go, as there are none.
	.globl masked
	.type masked,@function
masked:
	mov (%rdi),%eax
	and $3,%eax
	cmp $100,%eax
	ja .Lmaskedout
	jmp *.Lmasked_table(,%rax,8)
.Lmasked0:
	mov $10,%eax
	ret
.Lmasked1:
	mov $11,%eax
	ret
.Lmasked2:
	mov $12,%eax
	ret
.Lmasked3:
	mov $13,%eax
	ret
.Lmaskedout:
	mov $9,%eax
	ret
	.size masked, . - masked

# The check is of a byte where it lies in memory. It is read again, and the table ends where the check says.
	.globl narrow
	.type narrow,@function
narrow:
	cmpb $2,4(%rdi)
	mov %rsi,(%rdx)
	ja .Lnarrowout
	movzbl 4(%rdi),%eax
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
.Lnarrowout:
	mov $9,%eax
	ret
	.size narrow, . - narrow

# A number of 32 bits that nothing bounds: with something referred to behind the table, and without.
	.globl number
	.type number,@function
number:
	mov (%rdi),%eax
	jmp *.Lnumber_table(,%rax,8)
.Lnumber0:
	mov $10,%eax
	ret
.Lnumber1:
	mov $11,%eax
	ret
.Lnumber2:
	mov $12,%eax
	ret
	.size number, . - number

	.globl alone
	.type alone,@function
alone:
	mov (%rdi),%eax
	jmp *.Lalone_table(,%rax,8)
.Lalone0:
	mov $10,%eax
	ret
.Lalone1:
	mov $11,%eax
	ret
.Lalone2:
	mov $12,%eax
	ret
	.size alone, . - alone

	.globl main
	.type main,@function
main:
	lea .Lafter_padded(%rip),%rax
	lea .Lbehind(%rip),%rcx
	lea .Llast(%rip),%rdx
	xor %eax,%eax
	ret
	.size main, . - main

	.section .rodata
	.align 32
.Lmatching_table:
	.quad .Lmatching0, .Lmatching1, .Lmatching2
.Lpadded_table:
	.quad .Lpadded0, .Lpadded1, .Lpadded2
	.zero 16
.Lafter_padded:
	.quad 1234
.Llonger_table:
	.quad .Llonger0, .Llonger1, .Llonger2
.Loverwritten_table:
	.quad .Loverwritten0, .Loverwritten1, .Loverwritten2
.Lrewritten_table:
	.quad .Lrewritten0, .Lrewritten1, .Lrewritten2
.Lbyte_table:
	.quad .Lbyte0, .Lbyte1, .Lbyte2
.Lmasked_table:
	.quad .Lmasked0, .Lmasked1, .Lmasked2, .Lmasked3
.Lnarrow_table:
	.quad .Lnarrow0, .Lnarrow1, .Lnarrow2
.Lnumber_table:
	.quad .Lnumber0, .Lnumber1, .Lnumber2
.Lbehind:
	.asciz "behind the table of the byte"
	.align 8
.Llast:
	.quad 1
.Lpointed_table:
	.quad .Lpointed0, .Lpointed1, .Lpointed2
.Lpointed_at:
	.asciz "only a pointer says that this begins here"
	.align 8
.Llone_table:
	.quad .Llone0, .Llone1, .Llone2
	.asciz "nothing refers to what stands here"
.Lalone_table:
	.quad .Lalone0, .Lalone1, .Lalone2
	.asciz "nothing refers to what stands here either"
	.data
	.quad .Lpointed_at
	.section .note.GNU-stack,"",@progbits
