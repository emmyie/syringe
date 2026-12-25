/* Decode every 32-bit word through the shim: the worst damaged input there is.
 * A panic inside exarmo comes back as status 4, a name too long for the record stops the process. */
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "shim.h"

#define THREADS 4
static uint64_t step = 1;

typedef struct { uint64_t first, status[8], words, max_text, max_ops; } part;

static void *run(void *arg) {
    part *p = arg;
    s7_inst inst;
    uint8_t text[256];
    for (uint64_t w = p->first; w <= 0xffffffffu; w += THREADS * step) {
        uint8_t status = s7_decode((uint32_t)w, 0x400000, &inst);
        p->status[status & 7]++;
        p->words++;
        if (status == 0) {
            size_t n = s7_text((uint32_t)w, 0x400000, text, sizeof text);
            if (n > p->max_text) p->max_text = n;
            if (inst.n_ops > p->max_ops) p->max_ops = inst.n_ops;
        }
    }
    return 0;
}

int main(int argc, char **argv) {
    if (argc > 1) step = strtoull(argv[1], 0, 10);
    pthread_t threads[THREADS];
    part parts[THREADS];
    memset(parts, 0, sizeof parts);
    for (int i = 0; i < THREADS; i++) {
        parts[i].first = (uint64_t)i * step;
        pthread_create(&threads[i], 0, run, &parts[i]);
    }
    uint64_t status[8] = {0}, words = 0, max_text = 0, max_ops = 0;
    for (int i = 0; i < THREADS; i++) {
        pthread_join(threads[i], 0);
        words += parts[i].words;
        for (int s = 0; s < 8; s++) status[s] += parts[i].status[s];
        if (parts[i].max_text > max_text) max_text = parts[i].max_text;
        if (parts[i].max_ops > max_ops) max_ops = parts[i].max_ops;
    }
    printf("sweep: %llu words (every %llu), decoded %llu, unallocated %llu, undefined %llu, internal failures %llu, "
           "longest text %llu, most operands %llu\n",
           (unsigned long long)words, (unsigned long long)step, (unsigned long long)status[0],
           (unsigned long long)status[1], (unsigned long long)status[2], (unsigned long long)status[4],
           (unsigned long long)max_text, (unsigned long long)max_ops);
    return status[4] ? 1 : 0;
}
