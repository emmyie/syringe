#include "zx.h"
#include <Zydis/Zydis.h>
#include <string.h>
#include "opmap.inc"

static uint16_t reg_of(ZydisRegister r)
{
#define REG(class, number) ((uint16_t)(((class) << 8) | ((number) & 0xff)))
    if (r == ZYDIS_REGISTER_NONE) return 0;
    switch (ZydisRegisterGetClass(r)) {
    case ZYDIS_REGCLASS_GPR8:
        if (r <= ZYDIS_REGISTER_BL) return REG(ZX_GPR8, r - ZYDIS_REGISTER_AL);
        if (r <= ZYDIS_REGISTER_BH) return REG(ZX_GPR8H, r - ZYDIS_REGISTER_AH);
        if (r <= ZYDIS_REGISTER_DIL) return REG(ZX_GPR8, r - ZYDIS_REGISTER_SPL + 4);
        return REG(ZX_GPR8, r - ZYDIS_REGISTER_R8B + 8);
#define CASE(theirs, ours) case ZYDIS_REGCLASS_##theirs: return REG(ours, ZydisRegisterGetId(r));
    CASE(GPR16, ZX_GPR16) CASE(GPR32, ZX_GPR32) CASE(GPR64, ZX_GPR64) CASE(X87, ZX_X87)
    CASE(MMX, ZX_MMX) CASE(XMM, ZX_XMM) CASE(YMM, ZX_YMM) CASE(ZMM, ZX_ZMM) CASE(TMM, ZX_TMM)
    CASE(SEGMENT, ZX_SEGMENT) CASE(TEST, ZX_TEST) CASE(CONTROL, ZX_CONTROL)
    CASE(DEBUG, ZX_DEBUG) CASE(MASK, ZX_MASK)
#undef CASE
    case ZYDIS_REGCLASS_FLAGS: return REG(ZX_FLAGS, r - ZYDIS_REGISTER_FLAGS);
    case ZYDIS_REGCLASS_IP: return REG(ZX_IP, r - ZYDIS_REGISTER_IP);
    case ZYDIS_REGCLASS_TABLE: return REG(ZX_TABLE, r - ZYDIS_REGISTER_GDTR);
    case ZYDIS_REGCLASS_BOUND: return REG(ZX_BOUND, r - ZYDIS_REGISTER_BND0);
    default: return REG(ZX_OTHER, r - ZYDIS_REGISTER_BNDCFG);
    }
#undef REG
}

static uint32_t status_of(ZyanStatus s)
{
    if (ZYAN_SUCCESS(s)) return ZX_OK;
    if (s == ZYDIS_STATUS_NO_MORE_DATA) return ZX_TRUNCATED;
    if (s == ZYDIS_STATUS_INSTRUCTION_TOO_LONG) return ZX_TOO_LONG;
    return ZX_INVALID;
}

static void convert_operand(const ZydisDecodedOperand *in, zx_operand *o)
{
    o->visibility = in->visibility == ZYDIS_OPERAND_VISIBILITY_EXPLICIT ? 0
                  : in->visibility == ZYDIS_OPERAND_VISIBILITY_IMPLICIT ? 1 : 2;
    o->access = (uint8_t)(((in->actions & ZYDIS_OPERAND_ACTION_READ) ? ZX_READ : 0)
        | ((in->actions & ZYDIS_OPERAND_ACTION_WRITE) ? ZX_WRITE : 0)
        | ((in->actions & ZYDIS_OPERAND_ACTION_CONDREAD) ? ZX_COND_READ : 0)
        | ((in->actions & ZYDIS_OPERAND_ACTION_CONDWRITE) ? ZX_COND_WRITE : 0));
    o->size_bits = in->size;
    switch (in->type) {
    case ZYDIS_OPERAND_TYPE_REGISTER:
        o->kind = ZX_KIND_REGISTER;
        o->reg = reg_of(in->reg.value);
        break;
    case ZYDIS_OPERAND_TYPE_MEMORY:
        o->kind = ZX_KIND_MEMORY;
        o->segment = reg_of(in->mem.segment);
        o->base = reg_of(in->mem.base);
        o->index = reg_of(in->mem.index);
        o->scale = in->mem.scale;
        o->mem_type = in->mem.type == ZYDIS_MEMOP_TYPE_MEM ? ZX_MEM_ACCESS
                    : in->mem.type == ZYDIS_MEMOP_TYPE_AGEN ? ZX_MEM_ADDRESS_ONLY
                    : in->mem.type == ZYDIS_MEMOP_TYPE_MIB ? ZX_MEM_MIB : ZX_MEM_VECTOR;
        if (in->mem.disp.has_displacement) {
            o->flags = ZX_HAS_DISPLACEMENT;
            o->value = in->mem.disp.value;
        }
        break;
    case ZYDIS_OPERAND_TYPE_POINTER:
        o->kind = ZX_KIND_POINTER;
        o->segment = in->ptr.segment;
        o->value = in->ptr.offset;
        break;
    case ZYDIS_OPERAND_TYPE_IMMEDIATE:
        o->kind = ZX_KIND_IMMEDIATE;
        o->flags = (uint8_t)((in->imm.is_signed ? ZX_SIGNED : 0) | (in->imm.is_relative ? ZX_RELATIVE : 0));
        o->value = in->imm.value.s;
        break;
    default:
        break;
    }
}

uint32_t zx_decode(uint32_t mode, const uint8_t *code, size_t len, uint64_t address, zx_insn *out)
{
    ZydisDecoder decoder;
    ZydisDecodedInstruction in;
    ZydisDecodedOperand operands[ZYDIS_MAX_OPERAND_COUNT];

    memset(out, 0, sizeof *out);
    out->address = address;
    if (mode == ZX_MODE_64)
        ZydisDecoderInit(&decoder, ZYDIS_MACHINE_MODE_LONG_64, ZYDIS_STACK_WIDTH_64);
    else if (mode == ZX_MODE_32)
        ZydisDecoderInit(&decoder, ZYDIS_MACHINE_MODE_LEGACY_32, ZYDIS_STACK_WIDTH_32);
    else
        return out->status = ZX_BAD_ARGUMENT;
    /* 0f 18 /6 and /7 are left as the nops they are on the processors without instruction prefetch. */
    ZydisDecoderEnableMode(&decoder, ZYDIS_DECODER_MODE_IPREFETCH, ZYAN_FALSE);
    if (len == 0) return out->status = ZX_TRUNCATED;

    ZyanStatus status = ZydisDecoderDecodeFull(&decoder, code, len, &in, operands);
    if (!ZYAN_SUCCESS(status)) return out->status = (uint8_t)status_of(status);

    /* Instructions that only Xeon Phi KNC has: the same bytes are nothing on any x86-64 of today. */
    if (in.meta.isa_ext == ZYDIS_ISA_EXT_KNC || in.meta.isa_ext == ZYDIS_ISA_EXT_KNCE
        || in.meta.isa_ext == ZYDIS_ISA_EXT_KNCV)
        return out->status = ZX_INVALID;

    /* 66 on a near jump, call or return is ignored here, as Intel's processors do in 64-bit code. AMD's read
     * them differently, even in the length: they make the instruction pointer 16 bits wide and take a 16-bit
     * distance. Whoever gives these instructions a meaning has to refuse them; the prefix shows in the bytes. */
    out->op = zx_opmap[in.mnemonic];
    if (in.meta.branch_type == ZYDIS_BRANCH_TYPE_FAR) {
        if (in.meta.category == ZYDIS_CATEGORY_RET) out->op = ZX_OP_RETF;
        if (in.meta.category == ZYDIS_CATEGORY_CALL) out->op = ZX_OP_CALLF;
        if (in.meta.category == ZYDIS_CATEGORY_UNCOND_BR) out->op = ZX_OP_JMPF;
    }
    out->length = in.length;
    out->address_bits = in.address_width;
    out->operand_bits = in.operand_width;
    if (in.cpu_flags) {
        out->flags_read = in.cpu_flags->tested;
        out->flags_written = in.cpu_flags->modified;
        out->flags_zero = in.cpu_flags->set_0;
        out->flags_one = in.cpu_flags->set_1;
        out->flags_undefined = in.cpu_flags->undefined;
    }
    out->attributes = (uint16_t)(((in.attributes & ZYDIS_ATTRIB_HAS_LOCK) ? ZX_LOCK : 0)
        | ((in.attributes & ZYDIS_ATTRIB_HAS_REP) ? ZX_REP : 0)
        | ((in.attributes & ZYDIS_ATTRIB_HAS_REPE) ? ZX_REPE : 0)
        | ((in.attributes & ZYDIS_ATTRIB_HAS_REPNE) ? ZX_REPNE : 0));
    switch (in.meta.category) {
    case ZYDIS_CATEGORY_UNCOND_BR: out->flow = ZX_FLOW_JUMP; break;
    case ZYDIS_CATEGORY_COND_BR: out->flow = ZX_FLOW_BRANCH; break;
    case ZYDIS_CATEGORY_CALL: out->flow = ZX_FLOW_CALL; break;
    case ZYDIS_CATEGORY_RET: out->flow = ZX_FLOW_RETURN; break;
    case ZYDIS_CATEGORY_INTERRUPT:
    case ZYDIS_CATEGORY_SYSCALL:
    case ZYDIS_CATEGORY_SYSRET: out->flow = ZX_FLOW_SYSTEM; break;
    default: break;
    }
    unsigned n = in.operand_count < ZX_OPERANDS ? in.operand_count : ZX_OPERANDS;
    out->noperands = (uint8_t)n;
    if (!in.avx.broadcast.is_static)
        out->evex = (uint8_t)(in.avx.broadcast.mode & ZX_BROADCAST);
    out->evex |= (uint8_t)((in.avx.rounding.mode << ZX_ROUNDING_SHIFT) & ZX_ROUNDING);
    if (in.avx.has_sae) out->evex |= ZX_SAE;
    for (unsigned i = 0; i < n; i++) {
        convert_operand(&operands[i], &out->operands[i]);
        if (operands[i].encoding == ZYDIS_OPERAND_ENCODING_MASK) {
            out->operands[i].flags |= ZX_MASK_OPERAND;
            /* The bit of the prefix. The library's "zeroing mode" also covers compares into a mask register,
             * which write no {z}. */
            if (in.encoding == ZYDIS_INSTRUCTION_ENCODING_EVEX && in.raw.evex.z)
                out->operands[i].flags |= ZX_ZEROING;
        }
        if (operands[i].type == ZYDIS_OPERAND_TYPE_IMMEDIATE && operands[i].imm.is_relative) {
            ZyanU64 target;
            if (ZYAN_SUCCESS(ZydisCalcAbsoluteAddress(&in, &operands[i], address, &target))) {
                out->target = target;
                out->has_target = 1;
            }
        }
    }
    return out->status = ZX_OK;
}

/* Every field, in the order both test sides number them. */
#define HEADER_FIELDS(F) F(address) F(target) F(flags_read) F(flags_written) F(flags_zero) \
    F(flags_one) F(flags_undefined) F(op) F(length) F(status) F(flow) F(noperands) \
    F(has_target) F(address_bits) F(operand_bits) F(evex) F(attributes)
#define OPERAND_FIELDS(F) F(kind) F(access) F(visibility) F(flags) F(size_bits) F(reg) F(base) \
    F(index) F(segment) F(scale) F(mem_type) F(value)

uint64_t zx_hash(const zx_insn *insn)
{
    uint64_t h = 0xcbf29ce484222325u;
#define H(f) h = (h ^ (uint64_t)insn->f) * 0x100000001b3u;
    HEADER_FIELDS(H)
#undef H
#define H(f) h = (h ^ (uint64_t)insn->operands[k].f) * 0x100000001b3u;
    for (int k = 0; k < ZX_OPERANDS; k++) { OPERAND_FIELDS(H) }
#undef H
    return h;
}

static uint64_t pattern(uint64_t seed, uint64_t field)
{
    uint64_t x = seed * 0x9E3779B97F4A7C15u + field * 0xBF58476D1CE4E5B9u;
    return x ^ (x >> 31);
}

void zx_test_fill(zx_insn *out, size_t count, uint64_t seed)
{
    for (size_t i = 0; i < count; i++) {
        zx_insn *insn = &out[i];
        uint64_t field = 0;
#define S(f) insn->f = (__typeof__(insn->f))pattern(seed + i, field++);
        HEADER_FIELDS(S)
#undef S
#define S(f) insn->operands[k].f = (__typeof__(insn->operands[k].f))pattern(seed + i, field++);
        for (int k = 0; k < ZX_OPERANDS; k++) { OPERAND_FIELDS(S) }
#undef S
    }
}

uint32_t zx_test_check(const zx_insn *insn, uint64_t seed)
{
    uint32_t field = 0;
#define C(f) if (insn->f != (__typeof__(insn->f))pattern(seed, field)) return field + 1; field++;
    HEADER_FIELDS(C)
#undef C
#define C(f) if (insn->operands[k].f != (__typeof__(insn->operands[k].f))pattern(seed, field)) \
        return field + 1; field++;
    for (int k = 0; k < ZX_OPERANDS; k++) { OPERAND_FIELDS(C) }
#undef C
    return 0;
}
