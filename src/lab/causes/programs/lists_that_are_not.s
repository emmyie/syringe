# Functions that prepare and use a list of variable arguments almost as compilers do. In each, one thing is different, so
# that taking the arguments from a list in C would give something else. All have to be refused, but for the one that reads
# what nobody has written: there a warning is enough.
#
# In all of them the list is at 8(%rsp), the area of the saved registers at 32, and the first argument on the stack at 240.
	.text
	.macro	saved
	sub	$232,%rsp
	mov	%rsi,40(%rsp)
	mov	%rdx,48(%rsp)
	mov	%rcx,56(%rsp)
	mov	%r8,64(%rsp)
	mov	%r9,72(%rsp)
	.endm
	.macro	vectors
	sub	$232,%rsp
	test	%al,%al
	je	9f
	movaps	%xmm0,80(%rsp)
	movaps	%xmm1,96(%rsp)
9:
	.endm
	.macro	list count, at=8, above=240
	movl	$\count,\at(%rsp)
	movl	$48,\at+4(%rsp)
	lea	\above(%rsp),%rax
	mov	%rax,\at+8(%rsp)
	lea	32(%rsp),%rax
	mov	%rax,\at+16(%rsp)
	.endm
	.macro	function name
	.globl	\name
	.type	\name,@function
\name:
	.endm
	.macro	done name
	add	$232,%rsp
	ret
	.size	\name,.-\name
	.endm

	function beside                 # Next to the counter of the list runs another, which reaches a variable behind the area.
	saved
	list	8
	movq	$7,88(%rsp)
	xor	%eax,%eax
	lea	32(%rsp),%r10
	lea	240(%rsp),%r11
	mov	$8,%edx
	mov	$16,%ecx
1:	cmp	$47,%edx
	ja	2f
	mov	%edx,%esi
	add	(%r10,%rsi),%rax
	add	$8,%edx
	jmp	3f
2:	add	(%r11),%rax
	add	$8,%r11
3:	cmp	$56,%rcx
	jne	4f
	add	(%r10,%rcx),%rax
4:	add	$8,%rcx
	dec	%edi
	jne	1b
	done	beside

	function leaks                  # Somebody else gets the address of the variable that has the address of the list.
	saved
	list	8
	lea	8(%rsp),%rax
	mov	%rax,208(%rsp)
	lea	208(%rsp),%rdi
	call	through
	mov	208(%rsp),%rdx
	mov	(%rdx),%ecx
	cmp	$47,%ecx
	ja	1f
	mov	16(%rdx),%rsi
	add	(%rsi,%rcx),%rax
	jmp	2f
1:	mov	8(%rdx),%rsi
	add	(%rsi),%rax
2:	done	leaks

	function fills                  # The third variable argument is 7, whatever the caller gave.
	sub	$232,%rsp
	mov	%rsi,40(%rsp)
	mov	%rdx,48(%rsp)
	movq	$7,56(%rsp)
	list	8
	lea	8(%rsp),%rsi
	mov	$3,%edi
	call	take
	done	fills

	function skips                  # The list begins at the second variable argument.
	saved
	list	16
	mov	8(%rsp),%ecx
	mov	32(%rsp,%rcx),%rax
	addl	$8,8(%rsp)
	mov	8(%rsp),%ecx
	add	32(%rsp,%rcx),%rax
	done	skips

	function early                  # Reads the place of a register before that is saved.
	mov	-192(%rsp),%r10
	saved
	list	8
	mov	48(%rsp),%rax
	add	%r10,%rax
	done	early

	function not_used_up            # The list says that a sixth register is left, and that one is not saved.
	vectors
	list	40
	mov	%rdi,%rsi
	mov	$1,%edi
	lea	8(%rsp),%rsi
	call	take
	done	not_used_up

	function two_lists              # The second list begins one argument after the first.
	vectors
	list	48
	list	48, 208, 248
	mov	$1,%edi
	lea	8(%rsp),%rsi
	call	take
	mov	%rax,128(%rsp)
	mov	$1,%edi
	lea	208(%rsp),%rsi
	call	take
	lea	(%rax,%rax,2),%rax
	add	128(%rsp),%rax
	done	two_lists
	.section .note.GNU-stack,"",@progbits
