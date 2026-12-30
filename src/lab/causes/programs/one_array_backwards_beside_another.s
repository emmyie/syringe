# Like halves_with_one_pointer_32, but the second element is from another array: mirrored(n) is the sum of
# first32[i] ^ second32[n - 1 - i] for i under n. Its address holds the numbers of both arrays, and nothing but where the
# pointer starts says which of them it walks.
	.intel_syntax noprefix
	.text
	.globl mirrored
	.type mirrored, @function
mirrored:
	mov eax, edi
	and eax, 63
	mov ecx, eax
	xor esi, esi
	test ecx, ecx
	je 2f
	lea rdi, [rcx*4 + first32]
	mov edx, OFFSET first32
	lea rax, [rax*4 + first32]
1:	mov r8, rdx
	neg r8
	mov r9d, DWORD PTR [r8 + rax + second32 - 4]
	add rdx, 4
	xor r9d, DWORD PTR [rdx - 4]
	add rsi, r9
	cmp rdi, rdx
	jne 1b
2:	mov rax, rsi
	ret
	.size mirrored, .-mirrored
	.section .note.GNU-stack,"",@progbits
