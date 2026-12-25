/* Our flat instruction record. main.blood declares the same layout in Blood. */
#ifndef S7_SHIM_H
#define S7_SHIM_H
#include <stddef.h>
#include <stdint.h>

#define S7_MAX_OPERANDS 6
#define S7_NAME 24

typedef struct {
    uint8_t kind;                 /* exarmo_aarch64_operand_kind */
    uint8_t reg_class, reg_num;   /* register, memory base, first of a list, ZA index */
    uint8_t reg2_class, reg2_num; /* index register or memory offset register */
    uint8_t elem, lanes;          /* arrangement */
    uint8_t elem2, lanes2;        /* arrangement of a vector offset */
    uint8_t pred;                 /* 'z', 'm' or 0 */
    uint8_t mod_present, mod_kind;
    uint8_t sub;                  /* offset kind, ZA array, float width, condition, tile mask */
    uint8_t aux;                  /* writeback, list length, ZA tile */
    uint8_t flags;                /* S7_F_* */
    uint8_t aux2;                 /* ZA direction, vector group */
    int32_t mod_amount;           /* -1 where no amount is written */
    int32_t index;                /* element index, last ZA offset; -1 where none */
    int64_t imm;                  /* immediate, label offset, offset, bits, encoding */
    int64_t imm2;                 /* label alignment, float value bits, ZA offset */
    uint8_t list[4];              /* register numbers of a list */
    uint8_t list_class;
    uint8_t pad_[3];
    uint8_t name[S7_NAME];        /* symbol, system register or operation name */
} s7_operand;

#define S7_F_INDEX_REG 1
#define S7_F_MUL_VL 2
#define S7_F_HAS_INDEX 4

typedef struct {
    uint32_t word;
    uint8_t status, n_ops, unpredictable, flags_written;
    uint8_t flags_read, float_compare, branch_kind, branch_conditional;
    uint8_t has_target, pad_;
    uint16_t encoding;
    uint16_t mnemonic_id;
    uint16_t pad2_;
    uint32_t pad3_;
    uint64_t target;
    uint8_t mnemonic[S7_NAME];
    s7_operand ops[S7_MAX_OPERANDS];
} s7_inst;

_Static_assert(sizeof(s7_operand) == 72, "operand size");
_Static_assert(offsetof(s7_operand, kind) == 0, "kind");
_Static_assert(offsetof(s7_operand, reg_class) == 1, "reg_class");
_Static_assert(offsetof(s7_operand, reg_num) == 2, "reg_num");
_Static_assert(offsetof(s7_operand, reg2_class) == 3, "reg2_class");
_Static_assert(offsetof(s7_operand, reg2_num) == 4, "reg2_num");
_Static_assert(offsetof(s7_operand, elem) == 5, "elem");
_Static_assert(offsetof(s7_operand, lanes) == 6, "lanes");
_Static_assert(offsetof(s7_operand, pred) == 9, "pred");
_Static_assert(offsetof(s7_operand, mod_present) == 10, "mod_present");
_Static_assert(offsetof(s7_operand, sub) == 12, "sub");
_Static_assert(offsetof(s7_operand, flags) == 14, "flags");
_Static_assert(offsetof(s7_operand, mod_amount) == 16, "mod_amount");
_Static_assert(offsetof(s7_operand, index) == 20, "index");
_Static_assert(offsetof(s7_operand, imm) == 24, "imm");
_Static_assert(offsetof(s7_operand, imm2) == 32, "imm2");
_Static_assert(offsetof(s7_operand, list) == 40, "list");
_Static_assert(offsetof(s7_operand, name) == 48, "name");
_Static_assert(sizeof(s7_inst) == 488, "inst size");
_Static_assert(offsetof(s7_inst, status) == 4, "status");
_Static_assert(offsetof(s7_inst, n_ops) == 5, "n_ops");
_Static_assert(offsetof(s7_inst, branch_kind) == 10, "branch_kind");
_Static_assert(offsetof(s7_inst, encoding) == 14, "encoding");
_Static_assert(offsetof(s7_inst, target) == 24, "target");
_Static_assert(offsetof(s7_inst, mnemonic) == 32, "mnemonic");
_Static_assert(offsetof(s7_inst, ops) == 56, "ops");

uint8_t s7_decode(uint32_t word, uint64_t address, s7_inst *out);
size_t s7_text(uint32_t word, uint64_t address, uint8_t *text, size_t cap);
uint64_t s7_decode_loop(const uint8_t *bytes, size_t len);
void s7_sentinel(s7_inst *out);
uint64_t s7_sizeof_inst(void);
#endif
