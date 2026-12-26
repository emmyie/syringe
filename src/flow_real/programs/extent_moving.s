# A byte with no check in a program that may lie anywhere. Behind one table stands what only a pointer that the
# loader fills in refers to, behind the other what only a symbol names. Nothing here is run.
	.text

	.globl pointed
	.type pointed,@function
pointed:
	movzbl (%rdi),%eax
	lea .Lpointed_table(%rip),%rdx
	movslq (%rdx,%rax,4),%rax
	add %rdx,%rax
	jmp *%rax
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

	.globl named
	.type named,@function
named:
	movzbl (%rdi),%eax
	lea .Lnamed_table(%rip),%rdx
	movslq (%rdx,%rax,4),%rax
	add %rdx,%rax
	jmp *%rax
.Lnamed0:
	mov $10,%eax
	ret
.Lnamed1:
	mov $11,%eax
	ret
.Lnamed2:
	mov $12,%eax
	ret
	.size named, . - named

	.globl main
	.type main,@function
main:
	xor %eax,%eax
	ret
	.size main, . - main

	.section .rodata
	.align 4
.Lpointed_table:
	.long .Lpointed0-.Lpointed_table, .Lpointed1-.Lpointed_table, .Lpointed2-.Lpointed_table
.Lpointed_at:
	.asciz "only a pointer says that this begins here"
	.align 4
.Lnamed_table:
	.long .Lnamed0-.Lnamed_table, .Lnamed1-.Lnamed_table, .Lnamed2-.Lnamed_table
	.globl word
	.type word,@object
word:
	.asciz "only a symbol says that this begins here"
	.size word, . - word
	.section .data.rel.ro,"aw"
	.align 8
	.quad .Lpointed_at
	.section .note.GNU-stack,"",@progbits
