/* Walks a file with libdwarf and copies what a decompiler needs into flat records.
 * No recursion; every walk that follows offsets from the file has a fixed limit. */
#include <libgen.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <dwarf.h>
#include <libdwarf.h>
#include "shim.h"

#define MAX_DEPTH 256
#define MAX_DIES 3000000u
#define MAX_RECORDS 12000000u
#define MAX_POOL (512u << 20)
#define MAX_CHAIN 64
#define MAX_ERRORS 64

struct s7_file {
    s7_rec *rec;
    size_t n, cap;
    char *pool;
    size_t pool_n, pool_cap;
    Dwarf_Debug main, dwp;
    uint64_t dies, errors;
    int full;
};

/* One compile unit while it is walked. dbg is where its DIEs are: the file itself, a .dwo or the .dwp. */
typedef struct {
    s7_file *f;
    Dwarf_Debug dbg;
    char **files;
    Dwarf_Signed nfiles;
    Dwarf_Half version;
    Dwarf_Addr base;
    Dwarf_Die die; /* the DIE being described */
    uint64_t bytes; /* the unit's length: it cannot hold more DIEs than that */
} unit;

static uint32_t pool_add(s7_file *f, const char *s) {
    if (!s || !*s) return 0;
    size_t len = strlen(s) + 1;
    if (f->pool_n + len > MAX_POOL) { f->full = 1; return 0; }
    if (f->pool_n + len > f->pool_cap) {
        size_t cap = (f->pool_cap + len) * 2;
        char *p = realloc(f->pool, cap);
        if (!p) { f->full = 1; return 0; }
        f->pool = p, f->pool_cap = cap;
    }
    memcpy(f->pool + f->pool_n, s, len);
    f->pool_n += len;
    return (uint32_t)(f->pool_n - len);
}

static void emit(s7_file *f, uint32_t kind, uint32_t tag, uint32_t depth, uint32_t flags, uint64_t a, uint64_t b,
                 uint64_t c, const char *name, const char *file) {
    if (f->n == f->cap) {
        size_t cap = f->cap ? f->cap * 2 : 4096;
        s7_rec *p = cap > MAX_RECORDS ? 0 : realloc(f->rec, cap * sizeof *p);
        if (!p) { f->full = 1; return; }
        f->rec = p, f->cap = cap;
    }
    s7_rec r = {kind, tag, depth, flags, a, b, c, pool_add(f, name), pool_add(f, file)};
    f->rec[f->n++] = r;
}

/* Turns a libdwarf result into "there is a value"; an error is recorded, never ignored. */
static int ok(unit *u, int res, Dwarf_Error *err, const char *what) {
    if (res == DW_DLV_ERROR) {
        if (u->f->errors++ < MAX_ERRORS) {
            char msg[512];
            snprintf(msg, sizeof msg, "%s: %s", what, *err ? dwarf_errmsg(*err) : "no message");
            emit(u->f, S7_ERROR, 0, 0, 0, 0, 0, 0, msg, 0);
        }
        if (*err) dwarf_dealloc_error(u->dbg, *err);
        *err = 0;
    }
    return res == DW_DLV_OK;
}

static int attr(unit *u, Dwarf_Die die, Dwarf_Half num, Dwarf_Attribute *out) {
    Dwarf_Error err = 0;
    return ok(u, dwarf_attr(die, num, out, &err), &err, "attr");
}

/* dwz moves shared entries and strings into a second file. libdwarf does not open it: it gives the
 * offset in that file, or a placeholder for the string. Both are reported, never followed. */
static int in_another_file(unit *u, Dwarf_Attribute a) {
    Dwarf_Error err = 0;
    Dwarf_Half form = 0;
    if (!ok(u, dwarf_whatform(a, &form, &err), &err, "form")) return 0;
    if (form != DW_FORM_GNU_ref_alt && form != DW_FORM_GNU_strp_alt && form != DW_FORM_strp_sup
        && form != DW_FORM_ref_sup4 && form != DW_FORM_ref_sup8)
        return 0;
    if (u->f->errors++ < MAX_ERRORS)
        emit(u->f, S7_ERROR, 0, 0, 0, 0, 0, 0, "points into a supplementary (dwz) file, which is not read", 0);
    return 1;
}

/* The DIE an attribute refers to, inside the same file. */
static int referred(unit *u, Dwarf_Die die, Dwarf_Half num, Dwarf_Die *out) {
    Dwarf_Attribute a;
    if (!attr(u, die, num, &a)) return 0;
    Dwarf_Error err = 0;
    Dwarf_Off off = 0;
    Dwarf_Bool info = 1;
    int found = !in_another_file(u, a)
                && ok(u, dwarf_global_formref_b(a, &off, &info, &err), &err, "reference")
                && ok(u, dwarf_offdie_b(u->dbg, off, info, out, &err), &err, "referred DIE");
    dwarf_dealloc_attribute(a);
    return found;
}

/* An attribute of the DIE, or of the DIE it completes (abstract origin, specification). */
static int inherited(unit *u, Dwarf_Die die, Dwarf_Half num, Dwarf_Attribute *out, Dwarf_Die *holder) {
    Dwarf_Die at = die, next;
    for (int hop = 0; hop < 8; hop++) {
        if (attr(u, at, num, out)) { *holder = at; return 1; }
        if (!referred(u, at, DW_AT_abstract_origin, &next) && !referred(u, at, DW_AT_specification, &next)) break;
        if (at != die) dwarf_dealloc_die(at);
        at = next;
    }
    if (at != die) dwarf_dealloc_die(at);
    return 0;
}

static void release(Dwarf_Die die, Dwarf_Die holder, Dwarf_Attribute a) {
    dwarf_dealloc_attribute(a);
    if (holder != die) dwarf_dealloc_die(holder);
}

static const char *string_of(unit *u, Dwarf_Attribute a) {
    Dwarf_Error err = 0;
    char *s = 0;
    if (in_another_file(u, a)) return 0;
    return ok(u, dwarf_formstring(a, &s, &err), &err, "string") ? s : 0;
}

/* A constant of any constant form. */
static int constant(unit *u, Dwarf_Attribute a, uint64_t *out) {
    Dwarf_Error err = 0;
    Dwarf_Half form = 0;
    if (!ok(u, dwarf_whatform(a, &form, &err), &err, "form")) return 0;
    if (form == DW_FORM_sdata || form == DW_FORM_implicit_const) {
        Dwarf_Signed s = 0;
        if (!ok(u, dwarf_formsdata(a, &s, &err), &err, "signed constant")) return 0;
        *out = (uint64_t)s;
        return 1;
    }
    Dwarf_Unsigned v = 0;
    if (form == DW_FORM_data1 || form == DW_FORM_data2 || form == DW_FORM_data4 || form == DW_FORM_data8
        || form == DW_FORM_udata) {
        if (!ok(u, dwarf_formudata(a, &v, &err), &err, "constant")) return 0;
        *out = v;
        return 1;
    }
    return 0;
}

static int unsigned_attr(unit *u, Dwarf_Die die, Dwarf_Half num, uint64_t *out) {
    Dwarf_Attribute a;
    if (!attr(u, die, num, &a)) return 0;
    int found = constant(u, a, out);
    dwarf_dealloc_attribute(a);
    return found;
}

static const char *file_name(unit *u, uint64_t index) {
    /* DWARF 5 counts files from 0, earlier versions from 1. */
    if (u->version < 5) {
        if (!index) return 0;
        index--;
    }
    return index < (uint64_t)u->nfiles ? u->files[index] : 0;
}

/* The chain of types from a DIE's DW_AT_type, one record each. */
static void type_chain(unit *u, Dwarf_Die die, uint32_t depth) {
    Dwarf_Attribute a;
    Dwarf_Die holder, at, next;
    if (!inherited(u, die, DW_AT_type, &a, &holder)) return;
    dwarf_dealloc_attribute(a);
    int more = referred(u, holder, DW_AT_type, &at);
    if (holder != die) dwarf_dealloc_die(holder);
    for (int hop = 0; more && hop < MAX_CHAIN; hop++) {
        Dwarf_Error err = 0;
        Dwarf_Half tag = 0;
        uint64_t size = 0;
        const char *name = 0;
        if (!ok(u, dwarf_tag(at, &tag, &err), &err, "type tag")) break;
        if (attr(u, at, DW_AT_name, &a)) { name = string_of(u, a); dwarf_dealloc_attribute(a); }
        unsigned_attr(u, at, DW_AT_byte_size, &size);
        emit(u->f, S7_TYPE, tag, depth, 0, size, 0, 0, name, 0);
        if (tag == DW_TAG_array_type) { /* one record per dimension, with its element count */
            Dwarf_Die child, sib;
            int has = ok(u, dwarf_child(at, &child, &err), &err, "array child");
            for (int dim = 0; has && dim < MAX_CHAIN; dim++) {
                uint64_t count = 0, upper = 0;
                if (!unsigned_attr(u, child, DW_AT_count, &count)
                    && unsigned_attr(u, child, DW_AT_upper_bound, &upper))
                    count = upper + 1;
                Dwarf_Half ctag = 0;
                if (ok(u, dwarf_tag(child, &ctag, &err), &err, "dimension tag") && ctag == DW_TAG_subrange_type)
                    emit(u->f, S7_TYPE, ctag, depth, 0, count, 0, 0, 0, 0);
                has = ok(u, dwarf_siblingof_c(child, &sib, &err), &err, "array sibling");
                dwarf_dealloc_die(child);
                child = sib;
            }
            if (has) dwarf_dealloc_die(child);
        }
        /* A named struct or typedef says enough; follow the rest to the base. */
        int stop = tag == DW_TAG_structure_type || tag == DW_TAG_union_type || tag == DW_TAG_class_type
                   || tag == DW_TAG_enumeration_type || tag == DW_TAG_typedef || tag == DW_TAG_base_type
                   || tag == DW_TAG_subroutine_type;
        more = !stop && referred(u, at, DW_AT_type, &next);
        dwarf_dealloc_die(at);
        if (more) at = next;
    }
    if (more) dwarf_dealloc_die(at);
}

static void one_range(unit *u, uint32_t depth, uint64_t lo, uint64_t hi) {
#ifdef S7_PLANT_RANGE
    hi -= 1; /* planted fault: check.sh must notice */
#endif
    emit(u->f, S7_RANGE, 0, depth, 0, lo, hi, 0, 0, 0);
}

static void ranges(unit *u, Dwarf_Die die, uint32_t depth) {
    Dwarf_Error err = 0;
    Dwarf_Attribute a;
    if (attr(u, die, DW_AT_low_pc, &a)) {
        dwarf_dealloc_attribute(a);
        Dwarf_Addr lo = 0, hi = 0;
        Dwarf_Half form = 0;
        enum Dwarf_Form_Class class = DW_FORM_CLASS_UNKNOWN;
        if (ok(u, dwarf_lowpc(die, &lo, &err), &err, "low pc")
            && ok(u, dwarf_highpc_b(die, &hi, &form, &class, &err), &err, "high pc"))
            one_range(u, depth, lo, class == DW_FORM_CLASS_CONSTANT ? lo + hi : hi);
    }
    if (!attr(u, die, DW_AT_ranges, &a)) return;
    Dwarf_Half form = 0;
    Dwarf_Unsigned value = 0;
    Dwarf_Off off = 0;
    int got = ok(u, dwarf_whatform(a, &form, &err), &err, "ranges form");
    if (got && form == DW_FORM_rnglistx)
        got = ok(u, dwarf_formudata(a, &value, &err), &err, "range index");
    else if (got) {
        Dwarf_Bool info = 1;
        got = ok(u, dwarf_global_formref_b(a, &off, &info, &err), &err, "range offset");
        value = off;
    }
    if (got && u->version >= 5) {
        Dwarf_Rnglists_Head head = 0;
        Dwarf_Unsigned count = 0, at = 0;
        if (ok(u, dwarf_rnglists_get_rle_head(a, form, value, &head, &count, &at, &err), &err, "range list")) {
            for (Dwarf_Unsigned i = 0; i < count && i < MAX_DIES; i++) {
                unsigned len = 0, code = 0;
                Dwarf_Unsigned raw1 = 0, raw2 = 0, lo = 0, hi = 0;
                Dwarf_Bool missing = 0;
                if (!ok(u, dwarf_get_rnglists_entry_fields_a(head, i, &len, &code, &raw1, &raw2, &missing, &lo, &hi,
                                                             &err), &err, "range entry"))
                    break;
                /* libdwarf 2.3.4: offset pairs of a Clang split unit count from the skeleton's low pc,
                 * which it does not apply. */
                if (missing && code == DW_RLE_offset_pair && u->dbg != u->f->main && u->base)
                    missing = 0, lo = u->base + raw1, hi = u->base + raw2;
                if (missing) emit(u->f, S7_ERROR, 0, 0, 0, 0, 0, 0, "range address unavailable", 0);
                else if (code != DW_RLE_end_of_list && code != DW_RLE_base_address && code != DW_RLE_base_addressx
                         && lo != hi)
                    one_range(u, depth, lo, hi);
            }
            dwarf_dealloc_rnglists_head(head);
        }
    } else if (got) {
        Dwarf_Ranges *list = 0;
        Dwarf_Signed count = 0;
        Dwarf_Unsigned bytes = 0;
        Dwarf_Off real = 0;
        /* For a split unit .debug_ranges stays in the main file. */
        Dwarf_Debug where = u->dbg == u->f->main ? u->dbg : u->f->main;
        if (ok(u, dwarf_get_ranges_b(where, off, die, &real, &list, &count, &bytes, &err), &err, "ranges")) {
            Dwarf_Addr base = u->base;
            for (Dwarf_Signed i = 0; i < count; i++) {
                if (list[i].dwr_type == DW_RANGES_ADDRESS_SELECTION) base = list[i].dwr_addr2;
                else if (list[i].dwr_type == DW_RANGES_ENTRY && list[i].dwr_addr1 != list[i].dwr_addr2)
                    one_range(u, depth, base + list[i].dwr_addr1, base + list[i].dwr_addr2);
            }
            dwarf_dealloc_ranges(where, list, count);
        }
    }
    dwarf_dealloc_attribute(a);
}

/* One operation of a location expression. `nested` marks the inside of DW_OP_entry_value. */
static void operation(unit *u, uint32_t depth, uint32_t nested, Dwarf_Small op, uint64_t x, uint64_t y, uint64_t z) {
    const char *name = 0;
    dwarf_get_OP_name(op, &name);
    emit(u->f, S7_OP, op, depth, nested, x, y, z, name, 0);
}

static void expression(unit *u, Dwarf_Locdesc_c desc, Dwarf_Unsigned count, uint32_t depth) {
    Dwarf_Error err = 0;
    for (Dwarf_Unsigned i = 0; i < count && !u->f->full; i++) {
        Dwarf_Small op = 0;
        Dwarf_Unsigned x = 0, y = 0, z = 0, branch = 0;
        if (!ok(u, dwarf_get_location_op_value_c(desc, i, &op, &x, &y, &z, &branch, &err), &err, "operation")) break;
        if (op == DW_OP_implicit_value) { /* x bytes at address y */
            char hex[2 * 64 + 1] = "";
            const unsigned char *p = (const unsigned char *)(uintptr_t)y;
            for (Dwarf_Unsigned k = 0; k < x && k < 64; k++) snprintf(hex + 2 * k, 3, "%02x", p[k]);
            emit(u->f, S7_OP, op, depth, 0, x, 0, 0, hex, 0);
            continue;
        }
        if (op == DW_OP_addrx || op == DW_OP_GNU_addr_index || op == DW_OP_constx || op == DW_OP_GNU_const_index) {
            /* An index into .debug_addr means nothing to a caller: give the value it stands for. */
            Dwarf_Addr value = 0;
            if (ok(u, dwarf_debug_addr_index_to_addr(u->die, x, &value, &err), &err, "indexed address"))
                operation(u, depth, 0, op == DW_OP_addrx || op == DW_OP_GNU_addr_index ? DW_OP_addr : DW_OP_constu,
                          value, 0, 0);
            continue;
        }
        if (op != DW_OP_entry_value && op != DW_OP_GNU_entry_value) {
            operation(u, depth, 0, op, x, y, z);
            continue;
        }
        operation(u, depth, 0, op, x, 0, 0);
        Dwarf_Loc_Head_c head = 0;
        Dwarf_Unsigned n = 0;
        if (!ok(u, dwarf_loclist_from_expr_c(u->dbg, (Dwarf_Ptr)(uintptr_t)y, x, 8, 4, u->version, &head, &n, &err),
                &err, "entry value"))
            continue;
        Dwarf_Small lle = 0, source = 0;
        Dwarf_Unsigned r1, r2, ops = 0, bytes, e1, e2;
        Dwarf_Addr lo, hi;
        Dwarf_Bool missing = 0;
        Dwarf_Locdesc_c inner = 0;
        if (ok(u, dwarf_get_locdesc_entry_e(head, 0, &lle, &r1, &r2, &missing, &lo, &hi, &ops, &bytes, &inner, &source,
                                            &e1, &e2, &err), &err, "entry value expression"))
            for (Dwarf_Unsigned k = 0; k < ops; k++)
                if (ok(u, dwarf_get_location_op_value_c(inner, k, &op, &x, &y, &z, &branch, &err), &err, "inner op"))
                    operation(u, depth, 1, op, x, y, z);
        dwarf_dealloc_loc_head_c(head);
    }
}

static void location(unit *u, Dwarf_Die die, uint32_t depth) {
    Dwarf_Error err = 0;
    Dwarf_Attribute a;
    Dwarf_Die holder;
    if (inherited(u, die, DW_AT_const_value, &a, &holder)) {
        uint64_t v = 0;
        if (constant(u, a, &v)) emit(u->f, S7_CONST, 0, depth, 0, v, 0, 0, 0, 0);
        release(die, holder, a);
    }
    if (!attr(u, die, DW_AT_location, &a)) return;
    Dwarf_Loc_Head_c head = 0;
    Dwarf_Unsigned count = 0;
    if (ok(u, dwarf_get_loclist_c(a, &head, &count, &err), &err, "location list")) {
        for (Dwarf_Unsigned i = 0; i < count && i < MAX_DIES && !u->f->full; i++) {
            Dwarf_Small lle = 0, source = 0;
            Dwarf_Unsigned r1, r2, ops = 0, bytes, e1, e2;
            Dwarf_Addr lo = 0, hi = 0;
            Dwarf_Bool missing = 0;
            Dwarf_Locdesc_c desc = 0;
            if (!ok(u, dwarf_get_locdesc_entry_e(head, i, &lle, &r1, &r2, &missing, &lo, &hi, &ops, &bytes, &desc,
                                                 &source, &e1, &e2, &err), &err, "location entry"))
                break;
            if (missing) { emit(u->f, S7_ERROR, 0, 0, 0, 0, 0, 0, "location address unavailable", 0); continue; }
            if (source == DW_LKIND_expression) {
                emit(u->f, S7_LOC, 0, depth, 0, 0, 0, 0, 0, 0);
            } else {
                /* Entries that only move the base or end the list describe no location. */
                if (lle == DW_LLE_end_of_list || lle == DW_LLE_base_address || lle == DW_LLE_base_addressx) continue;
                if (lo == hi && lle != DW_LLE_default_location) continue;
                emit(u->f, S7_LOC, 0, depth, lle == DW_LLE_default_location ? 3 : 1, lo, hi, 0, 0, 0);
            }
            expression(u, desc, ops, depth);
        }
        dwarf_dealloc_loc_head_c(head);
    }
    dwarf_dealloc_attribute(a);
}

static int wanted(Dwarf_Half tag) {
    switch (tag) {
    case DW_TAG_subprogram: case DW_TAG_inlined_subroutine: case DW_TAG_formal_parameter: case DW_TAG_variable:
    case DW_TAG_member: case DW_TAG_enumerator: case DW_TAG_structure_type: case DW_TAG_union_type:
    case DW_TAG_class_type: case DW_TAG_enumeration_type: case DW_TAG_typedef:
        return 1;
    default:
        return 0;
    }
}

static void describe(unit *u, Dwarf_Die die, Dwarf_Half tag, uint32_t depth) {
    u->die = die;
    Dwarf_Attribute a;
    Dwarf_Die holder;
    const char *name = 0;
    uint64_t value = 0;
    char copy[4096] = "";
    if (inherited(u, die, DW_AT_name, &a, &holder)) {
        name = string_of(u, a);
        if (name) snprintf(copy, sizeof copy, "%s", name);
        release(die, holder, a);
    }
    if (tag == DW_TAG_member) unsigned_attr(u, die, DW_AT_data_member_location, &value);
    if (tag == DW_TAG_enumerator) unsigned_attr(u, die, DW_AT_const_value, &value);
    if (tag == DW_TAG_structure_type || tag == DW_TAG_union_type || tag == DW_TAG_class_type)
        unsigned_attr(u, die, DW_AT_byte_size, &value);
    emit(u->f, S7_DIE, tag, depth, 0, value, 0, 0, copy, 0);
    if (inherited(u, die, DW_AT_decl_line, &a, &holder)) {
        uint64_t line = 0, index = 0;
        const char *file = 0;
        constant(u, a, &line);
        if (unsigned_attr(u, holder, DW_AT_decl_file, &index)) file = file_name(u, index);
        release(die, holder, a);
        emit(u->f, S7_DECL, 0, depth, 0, line, 0, 0, 0, file);
    }
    if (tag == DW_TAG_subprogram || tag == DW_TAG_inlined_subroutine) ranges(u, die, depth);
    if (tag != DW_TAG_structure_type && tag != DW_TAG_union_type && tag != DW_TAG_class_type) type_chain(u, die, depth);
    if (tag == DW_TAG_variable || tag == DW_TAG_formal_parameter) location(u, die, depth);
}

/* Preorder over the DIE tree with an explicit stack. */
static void walk(unit *u, Dwarf_Die root) {
    Dwarf_Die stack[MAX_DEPTH];
    int depth = 0;
    Dwarf_Error err = 0;
    Dwarf_Die die = root, next;
    int owned = 0; /* the root belongs to the caller */
    uint64_t seen = 0;
    for (;;) {
        Dwarf_Half tag = 0;
        if (++u->f->dies > MAX_DIES) { u->f->full = 1; break; }
        /* libdwarf 2.3.4 can be led round in circles by a damaged file. */
        if (++seen > u->bytes) {
            emit(u->f, S7_ERROR, 0, 0, 0, 0, 0, 0, "more entries than bytes: the unit's tree loops", 0);
            break;
        }
        if (ok(u, dwarf_tag(die, &tag, &err), &err, "tag") && wanted(tag)) describe(u, die, tag, (uint32_t)depth);
        if (u->f->full) break;
        if (depth < MAX_DEPTH && ok(u, dwarf_child(die, &next, &err), &err, "child")) {
            stack[depth++] = die;
            die = next;
            owned = 1;
            continue;
        }
        /* No child: the next sibling, or an ancestor's. */
        for (;;) {
            if (depth == 0) goto done;
            int has = ok(u, dwarf_siblingof_c(die, &next, &err), &err, "sibling");
            dwarf_dealloc_die(die);
            if (has) { die = next; break; }
            die = stack[--depth];
            owned = depth > 0;
            if (depth == 0) goto done;
        }
    }
done:
    if (depth == 0 && die != root && owned) dwarf_dealloc_die(die);
    while (depth > 0) {
        if (die != root) dwarf_dealloc_die(die);
        die = stack[--depth];
    }
}

static void lines(unit *u, Dwarf_Die cu) {
    Dwarf_Error err = 0;
    Dwarf_Unsigned version = 0;
    Dwarf_Small tables = 0;
    Dwarf_Line_Context context = 0;
    if (!ok(u, dwarf_srclines_b(cu, &version, &tables, &context, &err), &err, "line table")) return;
    Dwarf_Line *line = 0;
    Dwarf_Signed count = 0;
    if (tables && ok(u, dwarf_srclines_from_linecontext(context, &line, &count, &err), &err, "lines")) {
        for (Dwarf_Signed i = 0; i < count && !u->f->full; i++) {
            Dwarf_Addr at = 0;
            Dwarf_Unsigned number = 0, column = 0;
            Dwarf_Bool stmt = 0, end = 0;
            char *file = 0;
            if (!ok(u, dwarf_lineaddr(line[i], &at, &err), &err, "line address")
                || !ok(u, dwarf_lineno(line[i], &number, &err), &err, "line number")
                || !ok(u, dwarf_lineoff_b(line[i], &column, &err), &err, "column")
                || !ok(u, dwarf_linebeginstatement(line[i], &stmt, &err), &err, "is_stmt")
                || !ok(u, dwarf_lineendsequence(line[i], &end, &err), &err, "end_sequence"))
                break;
            int has = !end && ok(u, dwarf_linesrc(line[i], &file, &err), &err, "line file");
            emit(u->f, S7_LINE, 0, 0, (stmt ? 1 : 0) | (end ? 2 : 0), at, number, column, 0, has ? file : 0);
            if (has) dwarf_dealloc(u->dbg, file, DW_DLA_STRING);
        }
    }
    dwarf_srclines_dealloc_b(context);
}

static void load_files(unit *u, Dwarf_Die cu) {
    Dwarf_Error err = 0;
    u->files = 0, u->nfiles = 0;
    if (!ok(u, dwarf_srcfiles(cu, &u->files, &u->nfiles, &err), &err, "source files")) u->nfiles = 0;
}

static void free_files(unit *u) {
    for (Dwarf_Signed i = 0; i < u->nfiles; i++) dwarf_dealloc(u->dbg, u->files[i], DW_DLA_STRING);
    if (u->files) dwarf_dealloc(u->dbg, u->files, DW_DLA_LIST);
}

static Dwarf_Debug open_path(s7_file *f, const char *path, int quiet) {
    Dwarf_Debug dbg = 0;
    Dwarf_Error err = 0;
    /* With room for the real path, libdwarf follows .gnu_debuglink and the build id to the debug file. */
    char found[8192] = "";
    int res = dwarf_init_path(path, found, sizeof found, DW_GROUPNUMBER_ANY, 0, 0, &dbg, &err);
    if (res == DW_DLV_OK) return dbg;
    if (!quiet) {
        char msg[512];
        snprintf(msg, sizeof msg, "open: %s", res == DW_DLV_ERROR && err ? dwarf_errmsg(err) : "no debug information");
        emit(f, S7_ERROR, 0, 0, 0, 0, 0, 0, msg, 0);
    }
    if (err) dwarf_dealloc_error(0, err);
    return 0;
}

/* The unit of a .dwp with this signature. Found by walking the units: in libdwarf 2.3.4 the DIE
 * that dwarf_die_from_hash_signature returns cannot resolve indexed addresses (dwarf_lowpc says
 * "no entry" without an error). The walk runs to its end so that the next one starts afresh. */
static Dwarf_Die unit_in_dwp(unit *u, const Dwarf_Sig8 *want, uint64_t *bytes) {
    Dwarf_Die found = 0;
    Dwarf_Unsigned past = 0;
    for (uint64_t i = 0; i < MAX_DIES; i++) {
        Dwarf_Error err = 0;
        Dwarf_Die cu = 0;
        Dwarf_Unsigned length, abbrev, typeoff, next;
        Dwarf_Half version, asize, lsize, xsize, type;
        Dwarf_Sig8 sig;
        Dwarf_Attribute a;
        memset(&sig, 0, sizeof sig);
        if (!ok(u, dwarf_next_cu_header_e(u->dbg, 1, &cu, &length, &version, &abbrev, &asize, &lsize, &xsize, &sig,
                                          &typeoff, &next, &type, &err), &err, "dwp unit header"))
            break;
        if (next <= past) {
            dwarf_dealloc_die(cu);
            break;
        }
        past = next;
        if (attr(u, cu, DW_AT_GNU_dwo_id, &a)) {
            ok(u, dwarf_formsig8_const(a, &sig, &err), &err, "dwo id");
            dwarf_dealloc_attribute(a);
        }
        if (!found && !memcmp(&sig, want, sizeof sig)) found = cu, *bytes = length;
        else dwarf_dealloc_die(cu);
    }
    return found;
}

/* The DIEs of a split unit: from the .dwp by signature, else from the .dwo the skeleton names. */
static void split_unit(s7_file *f, unit *skeleton, const char *path, Dwarf_Die cu, const char *dwo_name,
                       const char *comp_dir, Dwarf_Sig8 *signature) {
    Dwarf_Error err = 0;
    unit u = *skeleton;
    Dwarf_Die die = 0;
    Dwarf_Debug dwo = 0;
    if (f->dwp) {
        u.dbg = f->dwp;
        /* tied first: a DIE looked up before the tie does not learn where its addresses are */
        if (!ok(&u, dwarf_set_tied_dbg(u.dbg, f->main, &err), &err, "tie split unit")) return;
        die = unit_in_dwp(&u, signature, &u.bytes);
        if (!die) { emit(f, S7_ERROR, 0, 0, 0, 0, 0, 0, "no unit in the .dwp has this signature", 0); return; }
    } else {
        char where[8192], dir[4096];
        snprintf(dir, sizeof dir, "%s", path);
        /* next to the program first: a build tree may have moved */
        const char *base = strrchr(dwo_name, '/');
        snprintf(where, sizeof where, "%s/%s", dirname(dir), base ? base + 1 : dwo_name);
        dwo = open_path(f, where, 1);
        if (!dwo) {
            if (dwo_name[0] == '/') snprintf(where, sizeof where, "%s", dwo_name);
            else snprintf(where, sizeof where, "%s/%s", comp_dir, dwo_name);
            dwo = open_path(f, where, 0);
        }
        if (!dwo) return;
        u.dbg = dwo;
    }
    if (!f->dwp && !ok(&u, dwarf_set_tied_dbg(u.dbg, f->main, &err), &err, "tie split unit")) goto out;
    if (!die) {
        Dwarf_Die first = 0;
        Dwarf_Unsigned h, abbrev, typeoff, next;
        Dwarf_Half version, asize, lsize, xsize, type;
        Dwarf_Sig8 sig;
        if (!ok(&u, dwarf_next_cu_header_e(dwo, 1, &first, &h, &version, &abbrev, &asize, &lsize, &xsize, &sig,
                                           &typeoff, &next, &type, &err), &err, "split unit header"))
            goto out;
        die = first;
        u.bytes = h;
    }
    load_files(&u, die);
    if (u.nfiles) {
        walk(&u, die);
        free_files(&u);
    } else {
        /* libdwarf 2.3.4 does not read .debug_line.dwo. Clang writes none and counts in the main
         * file's table; GCC writes one, and then the names stay unknown. */
        Dwarf_Addr at = 0;
        Dwarf_Unsigned size = 0;
        Dwarf_Error e = 0;
        int has = dwarf_get_section_info_by_name(u.dbg, ".debug_line.dwo", &at, &size, &e);
        if (has == DW_DLV_ERROR) dwarf_dealloc_error(u.dbg, e);
        if (has != DW_DLV_OK) {
            u.files = skeleton->files, u.nfiles = skeleton->nfiles;
        }
        walk(&u, die);
        u.files = 0, u.nfiles = 0;
    }
    (void)cu;
out:
    if (die) dwarf_dealloc_die(die);
    if (dwo) dwarf_finish(dwo);
}

static void compile_unit(s7_file *f, const char *path, Dwarf_Die cu, Dwarf_Half version, uint64_t bytes,
                         Dwarf_Sig8 *signature) {
    Dwarf_Error err = 0;
    Dwarf_Attribute a;
    unit u = {f, f->main, 0, 0, version, 0, 0, bytes};
    char name[4096] = "", comp_dir[4096] = "", dwo_name[4096] = "";
    const struct { Dwarf_Half at; char *to; } texts[] = {
        {DW_AT_name, name}, {DW_AT_comp_dir, comp_dir}, {DW_AT_dwo_name, dwo_name}, {DW_AT_GNU_dwo_name, dwo_name}};
    for (int i = 0; i < 4; i++)
        if (attr(&u, cu, texts[i].at, &a)) {
            const char *s = string_of(&u, a);
            if (s) snprintf(texts[i].to, 4096, "%s", s);
            dwarf_dealloc_attribute(a);
        }
    if (!ok(&u, dwarf_lowpc(cu, &u.base, &err), &err, "unit low pc")) u.base = 0;
    emit(f, S7_CU, 0, 0, version, 0, 0, 0, dwo_name[0] ? "(split)" : name, comp_dir);
    load_files(&u, cu);
    lines(&u, cu);
    if (!dwo_name[0]) walk(&u, cu);
    if (dwo_name[0]) {
        /* DWARF 5 keeps the signature in the unit header, the GNU extension in an attribute. */
        if (attr(&u, cu, DW_AT_GNU_dwo_id, &a)) {
            ok(&u, dwarf_formsig8_const(a, signature, &err), &err, "dwo id");
            dwarf_dealloc_attribute(a);
        }
        split_unit(f, &u, path, cu, dwo_name, comp_dir, signature);
    }
    free_files(&u);
}

s7_file *s7dw_open(const uint8_t *path, size_t path_len, const uint8_t *dwp, size_t dwp_len) {
    s7_file *f = calloc(1, sizeof *f);
    if (!f) return 0;
    f->pool = calloc(1, 4096);
    if (!f->pool) { free(f); return 0; }
    f->pool_n = 1, f->pool_cap = 4096;
    char name[4096], package[4096];
    if (path_len >= sizeof name || dwp_len >= sizeof package) {
        emit(f, S7_ERROR, 0, 0, 0, 0, 0, 0, "path too long", 0);
        return f;
    }
    memcpy(name, path, path_len), name[path_len] = 0;
    memcpy(package, dwp, dwp_len), package[dwp_len] = 0;
    f->main = open_path(f, name, 0);
    if (!f->main) return f;
    if (dwp_len) f->dwp = open_path(f, package, 0);
    Dwarf_Unsigned past = 0;
    for (uint64_t units = 0; units < MAX_DIES && !f->full; units++) {
        Dwarf_Error err = 0;
        Dwarf_Die cu = 0;
        Dwarf_Unsigned length, abbrev, typeoff, next;
        Dwarf_Half version, asize, lsize, xsize, type;
        Dwarf_Sig8 sig;
        memset(&sig, 0, sizeof sig);
        unit u = {f, f->main, 0, 0, 0, 0, 0, 0};
        if (!ok(&u, dwarf_next_cu_header_e(f->main, 1, &cu, &length, &version, &abbrev, &asize, &lsize, &xsize, &sig,
                                           &typeoff, &next, &type, &err), &err, "unit header"))
            break;
        /* libdwarf 2.3.4 can hand out the same unit for ever after reading a damaged split unit. */
        if (next <= past) {
            emit(f, S7_ERROR, 0, 0, 0, 0, 0, 0, "the list of units does not advance", 0);
            dwarf_dealloc_die(cu);
            break;
        }
        past = next;
        compile_unit(f, name, cu, version, length, &sig);
        dwarf_dealloc_die(cu);
    }
    if (f->full) { f->full = 0; size_t n = f->n; if (n) f->n = n - 1;
        emit(f, S7_ERROR, 0, 0, 0, 0, 0, 0, "limit reached: output is incomplete", 0); }
    /* Everything is copied; give libdwarf's memory back. */
    if (f->dwp) dwarf_finish(f->dwp);
    dwarf_finish(f->main);
    f->main = f->dwp = 0;
    return f;
}

uint64_t s7dw_count(const s7_file *f) { return f->n; }

uint8_t s7dw_record(const s7_file *f, uint64_t index, s7_rec *out) {
    if (index >= f->n) return 0;
    *out = f->rec[index];
    return 1;
}

size_t s7dw_string(const s7_file *f, uint32_t offset, uint8_t *out, size_t cap) {
    if (offset >= f->pool_n) return 0;
    size_t len = strlen(f->pool + offset);
    if (len > cap) len = cap;
    memcpy(out, f->pool + offset, len);
    return len;
}

void s7dw_close(s7_file *f) {
    free(f->rec);
    free(f->pool);
    free(f);
}

void s7dw_sentinel(s7_rec *out) {
    s7_rec r = {11, 12, 13, 14, 0x1516, 0x1718, 0x191a, 21, 22};
    *out = r;
}
