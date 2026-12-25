/* The only interface between the decoder library and the rest of the program.
 * Nothing here comes from the library: these are our own types and numbers. */
#ifndef ZX_H
#define ZX_H
#include <stddef.h>
#include <stdint.h>

#define ZX_OPERANDS 10

enum { ZX_OK = 0, ZX_TRUNCATED = 1, ZX_INVALID = 2, ZX_TOO_LONG = 3, ZX_BAD_ARGUMENT = 4 };
enum { ZX_MODE_64 = 64, ZX_MODE_32 = 32 };
enum { ZX_KIND_NONE = 0, ZX_KIND_REGISTER, ZX_KIND_MEMORY, ZX_KIND_POINTER, ZX_KIND_IMMEDIATE };
enum { ZX_READ = 1, ZX_WRITE = 2, ZX_COND_READ = 4, ZX_COND_WRITE = 8 };
/* operand flags. ZX_MASK_OPERAND is the write mask of an EVEX instruction, ZX_ZEROING says that the elements it
 * leaves out become zero. */
enum { ZX_SIGNED = 1, ZX_RELATIVE = 2, ZX_HAS_DISPLACEMENT = 4, ZX_MASK_OPERAND = 8, ZX_ZEROING = 16 };
/* zx_insn.evex: the broadcast (1 1to2, 2 1to4, 3 1to8, 4 1to16, 5 1to32, 6 1to64, ...) in the low 4 bits, only if
 * the prefix chooses it; the rounding mode (1 rn, 2 rd, 3 ru, 4 rz) in the next 3; then "suppress all exceptions". */
enum { ZX_BROADCAST = 0x0f, ZX_ROUNDING_SHIFT = 4, ZX_ROUNDING = 0x70, ZX_SAE = 0x80 };
enum { ZX_MEM_ACCESS = 1, ZX_MEM_ADDRESS_ONLY = 2, ZX_MEM_MIB = 3, ZX_MEM_VECTOR = 4 };
enum { ZX_FLOW_NEXT = 0, ZX_FLOW_JUMP, ZX_FLOW_BRANCH, ZX_FLOW_CALL, ZX_FLOW_RETURN, ZX_FLOW_SYSTEM };
enum { ZX_LOCK = 1, ZX_REP = 2, ZX_REPE = 4, ZX_REPNE = 8 };
/* A register is class * 256 + number. 0 is "no register". */
enum {
    ZX_GPR8 = 1, ZX_GPR8H, ZX_GPR16, ZX_GPR32, ZX_GPR64, ZX_X87, ZX_MMX, ZX_XMM, ZX_YMM, ZX_ZMM,
    ZX_TMM, ZX_FLAGS, ZX_IP, ZX_SEGMENT, ZX_TABLE, ZX_TEST, ZX_CONTROL, ZX_DEBUG, ZX_MASK,
    ZX_BOUND, ZX_OTHER
};

typedef struct {
    uint8_t kind, access, visibility, flags;
    uint16_t size_bits;
    uint16_t reg, base, index, segment;
    uint8_t scale, mem_type;
    int64_t value; /* immediate, displacement, or the offset of a far pointer */
} zx_operand;

typedef struct {
    uint64_t address;
    uint64_t target; /* valid when has_target */
    uint32_t flags_read, flags_written, flags_zero, flags_one, flags_undefined;
    uint16_t op;
    uint8_t length, status;
    uint8_t flow, noperands, has_target, address_bits;
    uint8_t operand_bits, evex;
    uint16_t attributes;
    zx_operand operands[ZX_OPERANDS];
} zx_insn;

#define ZX_AT(type, field, offset) _Static_assert(offsetof(type, field) == (offset), #type "." #field)
_Static_assert(sizeof(zx_operand) == 24, "zx_operand size");
ZX_AT(zx_operand, kind, 0); ZX_AT(zx_operand, access, 1); ZX_AT(zx_operand, visibility, 2);
ZX_AT(zx_operand, flags, 3); ZX_AT(zx_operand, size_bits, 4); ZX_AT(zx_operand, reg, 6);
ZX_AT(zx_operand, base, 8); ZX_AT(zx_operand, index, 10); ZX_AT(zx_operand, segment, 12);
ZX_AT(zx_operand, scale, 14); ZX_AT(zx_operand, mem_type, 15); ZX_AT(zx_operand, value, 16);
_Static_assert(sizeof(zx_insn) == 288, "zx_insn size");
ZX_AT(zx_insn, address, 0); ZX_AT(zx_insn, target, 8); ZX_AT(zx_insn, flags_read, 16);
ZX_AT(zx_insn, flags_written, 20); ZX_AT(zx_insn, flags_zero, 24); ZX_AT(zx_insn, flags_one, 28);
ZX_AT(zx_insn, flags_undefined, 32); ZX_AT(zx_insn, op, 36); ZX_AT(zx_insn, length, 38);
ZX_AT(zx_insn, status, 39); ZX_AT(zx_insn, flow, 40); ZX_AT(zx_insn, noperands, 41);
ZX_AT(zx_insn, has_target, 42); ZX_AT(zx_insn, address_bits, 43);
ZX_AT(zx_insn, operand_bits, 44); ZX_AT(zx_insn, evex, 45); ZX_AT(zx_insn, attributes, 46);
ZX_AT(zx_insn, operands, 48);

/* Decode one instruction at code[0]. Returns the status, which is also in out->status.
 * On failure out->length is 0. */
uint32_t zx_decode(uint32_t mode, const uint8_t *code, size_t len, uint64_t address, zx_insn *out);
/* Linear sweep: fill at most cap records, stepping one byte over anything that does not
 * decode. Returns the number of records; *consumed is the number of bytes covered. */
size_t zx_decode_batch(uint32_t mode, const uint8_t *code, size_t len, uint64_t address,
                       zx_insn *out, size_t cap, uint64_t *consumed);
/* Copies the operation's name, without a terminator. Returns its length. */
size_t zx_op_name(uint32_t op, uint8_t *out, size_t cap);
uint64_t zx_hash(const zx_insn *insn);
/* For the binding tests: give every field of every record a value derived from seed,
 * or return 1 + the number of the first field that does not hold it. */
void zx_test_fill(zx_insn *out, size_t count, uint64_t seed);
uint32_t zx_test_check(const zx_insn *insn, uint64_t seed);
#endif
