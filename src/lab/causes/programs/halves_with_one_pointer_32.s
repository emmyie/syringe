# The same as halves_with_one_pointer for elements of 32 bits, where gcc keeps two pointers: the number of the array
# is doubled by a shift. halves32(n) is the sum of first32[i] ^ first32[n - 1 - i] for i under n / 2.
	.intel_syntax noprefix
	.text
	.globl halves32
	.type halves32, @function
halves32:
	mov eax, edi
	and eax, 63
	mov ecx, eax
	sar ecx, 1
	xor esi, esi
	test ecx, ecx
	je 2f
	movsxd rcx, ecx
	lea rdi, [rcx*4 + first32]
	mov edx, OFFSET first32
	lea rax, [rax*2 + first32]
	shl rax, 1
1:	mov r8, rdx
	neg r8
	mov r9d, DWORD PTR [r8 + rax - 4]
	add rdx, 4
	xor r9d, DWORD PTR [rdx - 4]
	add rsi, r9
	cmp rdi, rdx
	jne 1b
2:	mov rax, rsi
	ret
	.size halves32, .-halves32
	.section .note.GNU-stack,"",@progbits
