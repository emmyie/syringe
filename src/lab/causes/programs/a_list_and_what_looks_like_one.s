# anew starts its list a second time on one way out of a branch only: the way goes right to the head of a loop, and on
# the other way the first list goes on. spill has no list at all. It keeps its third argument 16 bytes behind the start
# of a variable, where a list would have it, and hands over the address of that variable and of its argument on the stack.
# asks calls through a pointer, and the address of the saved registers is still in rcx then. It is no argument.
	.text
	.globl anew
	.type anew,@function
anew:                                   # anew(n, a, b, c, d, e)
	mov	%rsi,-40(%rsp)
	mov	%rdx,-32(%rsp)
	mov	%rcx,-24(%rsp)
	mov	%r8,-16(%rsp)
	mov	%r9,-8(%rsp)
	movl	$8,-72(%rsp)
	lea	8(%rsp),%rax
	mov	%rax,-64(%rsp)
	lea	-48(%rsp),%r10
	mov	%r10,-56(%rsp)
	mov	-40(%rsp),%rax          # a
	mov	$8,%ecx
	test	$1,%dil
	jne	1f
	lea	(%rax,%rax,2),%rax      # a * 3 + b
	add	-32(%rsp),%rax
	ret
1:	lea	(%rax,%rax,2),%rax      # once more from a to e
	add	(%r10,%rcx),%rax
	add	$8,%ecx
	cmp	$48,%ecx
	jne	1b
	ret
	.size anew,.-anew

	.globl spill
	.type spill,@function
spill:                                  # spill(a, b, c, structure of three numbers)
	sub	$40,%rsp
	mov	%rdx,16(%rsp)
	mov	%rsi,(%rsp)
	mov	%rdi,8(%rsp)
	mov	%rsp,%rdi
	lea	48(%rsp),%rsi
	call	mixed
	add	16(%rsp),%rax
	add	$40,%rsp
	ret
	.size spill,.-spill
	.globl asks
	.type asks,@function
asks:                                   # asks(pointer to a function, a, ...)
	sub	$88,%rsp
	mov	%rdx,48(%rsp)
	mov	%rcx,56(%rsp)
	mov	%r8,64(%rsp)
	mov	%r9,72(%rsp)
	movl	$16,8(%rsp)
	movl	$48,12(%rsp)
	lea	96(%rsp),%rcx
	mov	%rcx,16(%rsp)
	lea	32(%rsp),%rcx
	mov	%rcx,24(%rsp)
	mov	(%rdi),%rax
	mov	%rsi,%rdi
	lea	8(%rsp),%rsi
	call	*%rax
	add	$1,%rax
	add	$88,%rsp
	ret
	.size asks,.-asks
	.section .note.GNU-stack,"",@progbits
