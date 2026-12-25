/* Under AddressSanitizer and UBSan: exact-size buffers, short and odd inputs, too-small outputs. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <exarmo/aarch64.h>
#include "shim.h"

#define CHECK(x) do { if (!(x)) { fprintf(stderr, "damaged: failed: %s\n", #x); return 1; } } while (0)

int main(void) {
    uint64_t state = 0x9e3779b97f4a7c15u, decoded = 0;
    for (int round = 0; round < 400000; round++) {
        state ^= state << 13, state ^= state >> 7, state ^= state << 17;
        uint32_t word = (uint32_t)state;
        s7_inst *inst = malloc(sizeof *inst);
        uint8_t status = s7_decode(word, state, inst); /* any address, so targets wrap */
        CHECK(status <= 2);
        exarmo_aarch64_instruction raw;
        if (exarmo_aarch64_decode_word(word, &raw) == EXARMO_AARCH64_STATUS_OK) {
            decoded++;
            /* every text buffer from nothing to whole, each exactly as long as it says */
            size_t full = exarmo_aarch64_instruction_text(&raw, state, NULL, 0);
            size_t cap = round % (full + 2);
            char *text = malloc(cap ? cap : 1);
            CHECK(exarmo_aarch64_instruction_text(&raw, state, text, cap) == full);
            free(text);
            exarmo_aarch64_operand *ops = malloc(sizeof *ops * (round % 3 + 1));
            CHECK(exarmo_aarch64_instruction_operands(&raw, ops, round % 3 + 1) <= S7_MAX_OPERANDS);
            free(ops);
        }
        free(inst);
    }
    for (size_t len = 0; len < 64; len++) { /* truncated code: a length that is no multiple of 4 */
        uint8_t *bytes = malloc(len ? len : 1);
        memset(bytes, 0x1f, len);
        s7_decode_loop(bytes, len);
        exarmo_aarch64_instruction raw;
        exarmo_aarch64_status s = exarmo_aarch64_decode_bytes(bytes, len, &raw);
        CHECK(len >= 4 || s == EXARMO_AARCH64_STATUS_TRUNCATED);
        free(bytes);
    }
    s7_inst s;
    s7_sentinel(&s);
    printf("damaged: 400000 random words (%llu decoded), lengths 0 to 63, short buffers: ok\n",
           (unsigned long long)decoded);
    return 0;
}
