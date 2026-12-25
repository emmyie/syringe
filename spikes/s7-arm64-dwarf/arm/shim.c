#include <string.h>
#include <exarmo/aarch64.h>
#include "shim.h"

_Static_assert(S7_MAX_OPERANDS == EXARMO_AARCH64_MAX_OPERANDS, "operand count");

/* A name too long for the field stops the process: truncating it would be silent. */
static void put_name(uint8_t out[S7_NAME], exarmo_aarch64_str s) {
    if (s.length >= S7_NAME) __builtin_trap();
    if (s.length) memcpy(out, s.data, s.length);
}

static void put_mod(s7_operand *o, exarmo_aarch64_modifier m) {
    o->mod_present = m.present;
    o->mod_kind = m.present ? m.kind : 0;
    o->mod_amount = m.present ? m.amount : -1;
}

static void convert(s7_operand *o, const exarmo_aarch64_operand *s) {
    o->kind = (uint8_t)s->kind;
    o->mod_amount = -1;
    o->index = -1;
    switch (s->kind) {
    case EXARMO_AARCH64_OPERAND_REG:
        o->reg_class = s->reg.reg.class_;
        o->reg_num = s->reg.reg.num;
        o->elem = s->reg.arrangement.element;
        o->lanes = s->reg.arrangement.lanes;
        o->index = s->reg.index;
        if (s->reg.has_index_reg) {
            o->flags |= S7_F_INDEX_REG;
            o->reg2_class = s->reg.index_reg.class_;
            o->reg2_num = s->reg.index_reg.num;
        }
        o->pred = (uint8_t)s->reg.predication;
        put_mod(o, s->reg.modifier);
        break;
    case EXARMO_AARCH64_OPERAND_IMM:
        o->imm = s->imm.value;
        put_mod(o, s->imm.modifier);
        break;
    case EXARMO_AARCH64_OPERAND_FP_IMM:
        o->sub = s->fp_imm.width;
        o->imm = (int64_t)s->fp_imm.bits;
        memcpy(&o->imm2, &s->fp_imm.value, 8);
        break;
    case EXARMO_AARCH64_OPERAND_LABEL:
        o->imm = s->label.offset;
        o->imm2 = s->label.pc_align;
        o->sub = s->label.pc_ahead;
        break;
    case EXARMO_AARCH64_OPERAND_MEM:
        o->reg_class = s->mem.base.class_;
        o->reg_num = s->mem.base.num;
        o->elem = s->mem.base_arrangement.element;
        o->lanes = s->mem.base_arrangement.lanes;
        o->aux = (uint8_t)s->mem.writeback;
        o->sub = (uint8_t)s->mem.offset.kind;
        if (s->mem.offset.kind == EXARMO_AARCH64_OFFSET_IMM) {
            o->imm = s->mem.offset.imm;
            if (s->mem.offset.mul_vl) o->flags |= S7_F_MUL_VL;
        } else if (s->mem.offset.kind != EXARMO_AARCH64_OFFSET_NONE) {
            o->reg2_class = s->mem.offset.reg.class_;
            o->reg2_num = s->mem.offset.reg.num;
            o->elem2 = s->mem.offset.arrangement.element;
            o->lanes2 = s->mem.offset.arrangement.lanes;
            put_mod(o, s->mem.offset.modifier);
        }
        break;
    case EXARMO_AARCH64_OPERAND_LIST:
        o->aux = s->list.len;
        for (int i = 0; i < s->list.len && i < 4; i++) o->list[i] = s->list.regs[i].num;
        o->list_class = s->list.len ? s->list.regs[0].class_ : 0;
        /* exarmo 0.4.0 gives some four-register ranges as their two ends only, although its header
         * says "the registers, in order". No two-register list has a stride of 3, so fill it in. */
        if (s->list.len == 2 && (s->list.regs[1].num - s->list.regs[0].num + 32) % 32 == 3) {
            o->aux = 4;
            for (int i = 0; i < 4; i++) o->list[i] = (uint8_t)((s->list.regs[0].num + i) % 32);
        }
        o->elem = s->list.arrangement.element;
        o->lanes = s->list.arrangement.lanes;
        o->index = s->list.index;
        break;
    case EXARMO_AARCH64_OPERAND_SYSREG:
        o->imm = s->sysreg.encoding;
        o->aux = s->sysreg.write;
        if (exarmo_aarch64_sysreg_name(s->sysreg.encoding, s->sysreg.write, (char *)o->name, S7_NAME) >= S7_NAME)
            __builtin_trap();
        break;
    case EXARMO_AARCH64_OPERAND_SYSOP:
        o->imm = s->sysop.index;
        o->imm2 = s->sysop.field;
        if (s->sysop.index >= EXARMO_AARCH64_SYSOP_COUNT) __builtin_trap();
        put_name(o->name, exarmo_aarch64_sysops[s->sysop.index].name);
        break;
    case EXARMO_AARCH64_OPERAND_COND:
        o->sub = s->cond;
        break;
    case EXARMO_AARCH64_OPERAND_SYMBOL:
        o->imm = s->symbol.bits;
        put_name(o->name, s->symbol.name);
        break;
    case EXARMO_AARCH64_OPERAND_ZA_SLICE:
        o->sub = (uint8_t)s->za_slice.array;
        o->aux = s->za_slice.tile;
        o->pred = (uint8_t)s->za_slice.direction;
        o->elem = s->za_slice.arrangement.element;
        o->lanes = s->za_slice.arrangement.lanes;
        if (s->za_slice.has_index) {
            o->flags |= S7_F_HAS_INDEX;
            o->reg_class = s->za_slice.index.class_;
            o->reg_num = s->za_slice.index.num;
        }
        o->imm2 = s->za_slice.offset;
        o->index = s->za_slice.last;
        if (s->za_slice.mul_vl) o->flags |= S7_F_MUL_VL;
        o->aux2 = s->za_slice.vector_group;
        break;
    case EXARMO_AARCH64_OPERAND_TILE_MASK:
        o->sub = s->tile_mask;
        break;
    case EXARMO_AARCH64_OPERAND_MODIFIER:
        put_mod(o, s->modifier);
        break;
    default:
        break;
    }
}

uint8_t s7_decode(uint32_t word, uint64_t address, s7_inst *out) {
    exarmo_aarch64_instruction inst;
    memset(out, 0, sizeof *out);
    out->word = word;
    exarmo_aarch64_status status = exarmo_aarch64_decode_word(word, &inst);
    out->status = (uint8_t)status;
    if (status != EXARMO_AARCH64_STATUS_OK) return out->status;

    exarmo_aarch64_operand ops[S7_MAX_OPERANDS];
    size_t n = exarmo_aarch64_instruction_operands(&inst, ops, S7_MAX_OPERANDS);
    if (n > S7_MAX_OPERANDS) __builtin_trap();
    out->n_ops = (uint8_t)n;
    for (size_t i = 0; i < n; i++) convert(&out->ops[i], &ops[i]);
    /* exarmo 0.4.0 writes DSB's nXS form as "dsb nshnxs" but names the operand "nsh", which is
     * the other barrier. Keep the whole name. */
    if (exarmo_aarch64_instruction_encoding(&inst) == EXARMO_AARCH64_ENC_DsbBonBarriers && n == 1) {
        uint8_t *end = memchr(out->ops[0].name, 0, S7_NAME - 4);
        if (end && end != out->ops[0].name) memcpy(end, "nxs", 3);
    }

    exarmo_aarch64_flag_effect f = exarmo_aarch64_instruction_flags(&inst);
    exarmo_aarch64_branch b = exarmo_aarch64_instruction_branch(&inst, address);
    out->unpredictable = exarmo_aarch64_instruction_unpredictable(&inst);
    out->flags_written = f.writes;
    out->flags_read = f.reads;
    out->float_compare = f.float_compare;
    out->branch_kind = b.kind;
    out->branch_conditional = b.conditional;
    out->has_target = b.has_target;
    out->target = b.target;
    out->encoding = (uint16_t)exarmo_aarch64_instruction_encoding(&inst);
    out->mnemonic_id = (uint16_t)exarmo_aarch64_instruction_mnemonic(&inst);
    put_name(out->mnemonic, exarmo_aarch64_mnemonic_name(exarmo_aarch64_instruction_mnemonic(&inst)));
#ifdef S7_PLANT_OPERAND
    /* Planted fault: the third operand of ADD (shifted register) is off by one register. */
    if (n == 3 && !strcmp((const char *)out->mnemonic, "add") && out->ops[2].kind == EXARMO_AARCH64_OPERAND_REG)
        out->ops[2].reg_num ^= 1;
#endif
    return out->status;
}

size_t s7_text(uint32_t word, uint64_t address, uint8_t *text, size_t cap) {
    exarmo_aarch64_instruction inst;
    if (exarmo_aarch64_decode_word(word, &inst) != EXARMO_AARCH64_STATUS_OK) return 0;
    size_t n = exarmo_aarch64_instruction_text(&inst, address, (char *)text, cap);
    if (n >= cap) __builtin_trap();
    return n;
}

/* Bare decoding, without building a record: what the record costs on top is measured from Blood. */
uint64_t s7_decode_loop(const uint8_t *bytes, size_t len) {
    uint64_t ok = 0;
    exarmo_aarch64_instruction inst;
    for (size_t i = 0; i + 4 <= len; i += 4) {
        uint32_t word;
        memcpy(&word, bytes + i, 4);
        if (exarmo_aarch64_decode_word(word, &inst) == EXARMO_AARCH64_STATUS_OK)
            ok += 1 + exarmo_aarch64_instruction_encoding(&inst);
    }
    return ok;
}

/* Every field gets its own value, so two swapped fields cannot look right. */
void s7_sentinel(s7_inst *out) {
    memset(out, 0, sizeof *out);
    out->word = 0x01020304;
    out->status = 5; out->n_ops = 6; out->unpredictable = 7; out->flags_written = 8;
    out->flags_read = 9; out->float_compare = 10; out->branch_kind = 11; out->branch_conditional = 12;
    out->has_target = 13; out->encoding = 1400; out->mnemonic_id = 1500;
    out->target = 0x1122334455667788u;
    out->mnemonic[0] = 16; out->mnemonic[S7_NAME - 1] = 17;
    for (int i = 0; i < S7_MAX_OPERANDS; i++) {
        s7_operand *o = &out->ops[i];
        uint8_t b = (uint8_t)(20 + 32 * i);
        o->kind = b; o->reg_class = b + 1; o->reg_num = b + 2; o->reg2_class = b + 3; o->reg2_num = b + 4;
        o->elem = b + 5; o->lanes = b + 6; o->elem2 = b + 7; o->lanes2 = b + 8; o->pred = b + 9;
        o->mod_present = b + 10; o->mod_kind = b + 11; o->sub = b + 12; o->aux = b + 13; o->flags = b + 14;
        o->aux2 = b + 15; o->mod_amount = -100 - i; o->index = -200 - i; o->imm = -300 - i; o->imm2 = 400 + i;
        for (int k = 0; k < 4; k++) o->list[k] = (uint8_t)(b + 16 + k);
        o->list_class = b + 20; o->name[0] = b + 21; o->name[S7_NAME - 1] = b + 22;
    }
}

uint64_t s7_sizeof_inst(void) { return sizeof(s7_inst); }
