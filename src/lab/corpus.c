/* Code for the instruction check to take runs of instructions from. seq.py compiles it with several compilers and
 * levels; nothing here is ever run as a program. What matters is a wide mix of widths, signs, flags carried from one
 * instruction to the next, partial registers and vector lanes. */
#include <stdint.h>
#include <string.h>

typedef uint8_t u8;
typedef uint16_t u16;
typedef uint32_t u32;
typedef uint64_t u64;
typedef int8_t i8;
typedef int16_t i16;
typedef int32_t i32;
typedef int64_t i64;
typedef unsigned __int128 u128;

u8 narrow[64];
u16 shorts[64];
u32 words[64];
u64 quads[64];

u32 mix32(u32 a, u32 b) { a ^= b << 13; a ^= a >> 17; a += b * 0x9e3779b9u; return (a << 7) | (a >> 25); }
u64 mix64(u64 a, u64 b) { a ^= a >> 30; a *= 0xbf58476d1ce4e5b9ull; a ^= b; a = (a >> 41) | (a << 23); return a; }
u16 swap16(u16 a) { return (u16)((a >> 8) | (a << 8)); }
u32 swap32(u32 a) { return __builtin_bswap32(a); }
u64 swap64(u64 a) { return __builtin_bswap64(a) + __builtin_bswap16((u16)a); }

u8 bytes_of(u32 a, u8 c) { u8 lo = a, hi = a >> 8; lo += c; hi ^= lo; hi -= c; return (u8)(lo * 3 + hi); }
u32 high_low(u32 a) { u8 h = a >> 8, l = a; return (u32)h * 256 + (u8)(l + h) + ((a & 0xff00) >> 8); }
u32 partial(u32 a, u16 b, u8 c) { u16 x = a; x += b; u8 y = x >> 8; y |= c; return ((u32)y << 16) | x; }
i64 widen(i8 a, i16 b, i32 c, i64 d) { return (i64)a * b + (i64)c - d + (u8)a + (u16)b + (u32)c; }

u32 divide(u32 a, u32 b) { return a / (b | 1) + a % (b | 1); }
i32 sdivide(i32 a, i32 b) { b |= 1; if (b == -1) b = 7; return a / b + a % b; }
u64 divide64(u64 a, u64 b) { return a / (b | 1) ^ a % (b | 1); }
i64 sdivide64(i64 a, i64 b) { b &= 0xffff; b |= 1; return a / b - a % b; }
u32 by_constant(u32 a, i32 b) { return a / 7 + a % 10 + (u32)(b / 3) + (u32)(b % 5) + b / 16 + b % 8; }
u64 by_constant64(u64 a, i64 b) { return a / 1000000007ull + (u64)(b / 9) + (u64)(b % 11); }

u64 add128(u64 a, u64 b, u64 c, u64 d) { u128 x = ((u128)a << 64 | b) + ((u128)c << 64 | d); return (u64)x ^ (u64)(x >> 64); }
u64 sub128(u64 a, u64 b, u64 c, u64 d) { u128 x = ((u128)a << 64 | b) - ((u128)c << 64 | d); return (u64)x + (u64)(x >> 64); }
u64 mul128(u64 a, u64 b) { u128 x = (u128)a * b; return (u64)(x >> 64) - (u64)x; }
i64 smul128(i64 a, i64 b) { __int128 x = (__int128)a * b; return (i64)(x >> 64) ^ (i64)x; }
u128 shift128(u128 a, unsigned n) { return (a << (n & 127)) | (a >> ((n * 7) & 127)); }

int carries(u32 a, u32 b, u32 c, u32 *out) { u32 s; int k = __builtin_add_overflow(a, b, &s); k += __builtin_add_overflow(s, c, &s); *out = s; return k; }
int borrows(u64 a, u64 b, u64 c) { u64 s; int k = __builtin_sub_overflow(a, b, &s); k |= __builtin_sub_overflow(s, c, &s); return k * 3 + (int)s; }
int overflows(i32 a, i32 b, i8 c, i8 d) { i32 s; i8 t; int k = __builtin_mul_overflow(a, b, &s); k += 2 * __builtin_add_overflow(c, d, &t); return k + s + t; }
u64 saturate(u64 a, u64 b) { u64 s = a + b; return s < a ? ~0ull : s - (a < b); }

u32 compare(i32 a, i32 b, u32 c, u32 d) { return (a < b) + 2 * (a <= b) + 4 * (c < d) + 8 * (c >= d) + 16 * (a == b) + 32 * (c > d) + 64 * (a > b); }
i32 choose(i32 a, i32 b, i32 c) { i32 m = a < b ? a : b; m = m > c ? m : c; return (u32)a > (u32)b ? m : -m; }
u64 absolute(i64 a, i32 b, i16 c) { return (u64)(a < 0 ? -a : a) + (b < 0 ? -(u32)b : (u32)b) + (c < 0 ? -c : c); }
int range(u8 c) { return (c >= 'a' && c <= 'z') | ((c >= '0' && c <= '9') << 1) | ((c == ' ' || c == '\n') << 2); }

u64 bits(u64 a, u32 b, unsigned n) { u64 r = __builtin_popcountll(a) + __builtin_popcount(b); r += __builtin_ctzll(a | 1ull << 63); r += __builtin_clz(b | 1); r ^= (a >> (n & 63)) & 1; r |= 1ull << (n & 63); r &= ~(1ull << ((n * 3) & 63)); return r ^ (a & -a) ^ (a & (a - 1)) ^ (~a & b); }
u32 fields(u32 a, u32 b) { struct { u32 x : 5, y : 11, z : 7, w : 9; } s; memcpy(&s, &a, 4); s.y += b; s.z ^= s.x; s.w -= s.y; u32 r; memcpy(&r, &s, 4); return r; }
u32 shifts(u32 a, i32 b, unsigned n) { n &= 31; return (a << n) + (a >> n) + (u32)(b >> n) + ((a << n) | (a >> ((32 - n) & 31))) + (u16)((u16)a << (n & 15)) + (u8)((i8)b >> (n & 7)); }
u64 shifts64(u64 a, i64 b, unsigned n) { return (a << (n & 63)) ^ (a >> (n & 63)) ^ (u64)(b >> (n & 63)) ^ ((a >> (n & 63)) | (a << ((64 - n) & 63))) ^ (a << 5) ^ (a >> 7) ^ (u64)(b >> 63); }

u64 memory(u64 i, u64 j) { i &= 7; j &= 7; words[i] += words[j] * 3; shorts[j] ^= shorts[i] >> 3; narrow[i] -= narrow[j]; quads[j]++; return quads[i] + words[j] + (i16)shorts[i] + (i8)narrow[j]; }
u32 sum(const u32 *p, u64 n) { u32 s = 0; for (u64 i = 0; i < (n & 15); i++) s = (s << 1) + p[i] + (s >> 31); return s; }
void copy(u64 *d, const u64 *s) { d[0] = s[1]; d[1] = s[0] + s[2]; d[2] = s[3] ^ d[0]; d[3] += d[1]; }
u64 locals(u64 a, u64 b) { volatile u64 x[8]; volatile u32 y[8]; x[a & 7] = a; y[b & 7] = (u32)b; x[1] = x[a & 7] + y[b & 7]; y[2] += (u32)x[1]; return x[1] + y[2]; }

typedef u8 v16qu __attribute__((vector_size(16)));
typedef i8 v16qi __attribute__((vector_size(16)));
typedef u16 v8hu __attribute__((vector_size(16)));
typedef i16 v8hi __attribute__((vector_size(16)));
typedef u32 v4su __attribute__((vector_size(16)));
typedef i32 v4si __attribute__((vector_size(16)));
typedef u64 v2du __attribute__((vector_size(16)));

v16qu lanes8(v16qu a, v16qu b) { v16qu s = a + b, d = a - b; v16qu m = (v16qu)(a > b); return (s & m) | (d & ~m) ^ (v16qu)(a == b) ^ (a >> 3) ^ (b << 2); }
v8hu lanes16(v8hu a, v8hu b) { v8hu s = a * b; v8hi c = (v8hi)a >> 5; return s + (v8hu)c + (v8hu)((v8hi)a < (v8hi)b) + (a >> 7) + (b << 9); }
v4su lanes32(v4su a, v4su b) { v4su r = a * b + (a ^ b); r += (v4su)((v4si)a >> 7); r ^= (v4su)((v4si)a > (v4si)b); return (r << 11) | (r >> 21); }
v2du lanes64(v2du a, v2du b) { return (a + b) ^ (a << 13) ^ (b >> 9) ^ (a - b); }
v4su shuffle(v4su a, v4su b) { v4su r = __builtin_shufflevector(a, b, 2, 5, 0, 7); v4su t = __builtin_shufflevector(a, a, 3, 2, 1, 0); return r + t; }
v16qu shuffle8(v16qu a, v16qu b) { return __builtin_shufflevector(a, b, 0, 16, 1, 17, 2, 18, 3, 19, 4, 20, 5, 21, 6, 22, 7, 23) ^ __builtin_shufflevector(a, b, 15, 14, 13, 12, 11, 10, 9, 8, 7, 6, 5, 4, 3, 2, 1, 0); }
v4si widen8(v16qi a) { v4si r = {a[0], a[5], a[10], a[15]}; return r; }
v8hu narrow16(v4su a, v4su b) { v8hu r = {a[0], a[1], a[2], a[3], b[0], b[1], b[2], b[3]}; return r; }
u32 lane_sum(v4su a, v2du b) { return a[0] + a[1] * a[2] - a[3] + (u32)b[0] + (u32)(b[1] >> 32); }
void vectors(u8 *d, const u8 *s) { v16qu a, b; memcpy(&a, s, 16); memcpy(&b, s + 16, 16); a = a + b; v4su c = (v4su)a * (v4su)b; memcpy(d, &a, 16); memcpy(d + 16, &c, 16); }
void loop8(u8 *restrict d, const u8 *restrict s) { for (int i = 0; i < 64; i++) d[i] = (u8)(s[i] * 5 + d[i]) ^ (s[i] >> 2); }
void loop16(i16 *restrict d, const i16 *restrict s) { for (int i = 0; i < 32; i++) { int x = d[i] + s[i]; d[i] = x > 32767 ? 32767 : x < -32768 ? -32768 : x; } }
void loop32(u32 *restrict d, const i16 *restrict s) { for (int i = 0; i < 16; i++) d[i] += (u32)s[i] * s[i + 1]; }

u64 counter;
u32 flag;
u64 atomics(u64 a, u32 b) {
    u64 r = __atomic_fetch_add(&counter, a, __ATOMIC_SEQ_CST);
    __atomic_fetch_sub(&flag, b, __ATOMIC_SEQ_CST);
    __atomic_fetch_and(&quads[a & 7], r, __ATOMIC_SEQ_CST);
    __atomic_fetch_or(&words[b & 7], b, __ATOMIC_SEQ_CST);
    __atomic_fetch_xor(&shorts[a & 7], (u16)b, __ATOMIC_SEQ_CST);
    r += __atomic_add_fetch(&narrow[b & 7], 1, __ATOMIC_SEQ_CST) == 0;
    r += __atomic_exchange_n(&flag, b, __ATOMIC_SEQ_CST);
    u32 expected = b;
    r += __atomic_compare_exchange_n(&flag, &expected, b + 1, 0, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST);
    u64 want = a;
    while (!__atomic_compare_exchange_n(&counter, &want, want * 3, 1, __ATOMIC_SEQ_CST, __ATOMIC_SEQ_CST)) ;
    return r + expected + want;
}
struct block { u64 v[11]; };
void clear(struct block *p, u64 *q) { memset(p, 0, sizeof *p); *q += p->v[3]; }
void assign(struct block *a, const struct block *b, u64 *q) { *a = *b; *q = a->v[1] + b->v[2]; }
void fill_bytes(u8 *p, int c) { memset(p, c, 67); p[1]++; }
void move_bytes(u8 *d, const u8 *s) { memcpy(d, s, 71); d[0] ^= d[70]; }
