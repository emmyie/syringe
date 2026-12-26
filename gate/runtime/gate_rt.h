/* What the driver and the observers of a test program share. */
#include <stddef.h>
#include <stdint.h>

void gate_object(const void *base, size_t size);      /* something a pointer may point into */
void gate_fence(const void *end);                     /* close the page that starts there, in builds that do */
uint64_t gate_normal(const void *p);                  /* a pointer as (object, offset), the same in every build */
void gate_seed(uint64_t seed);
uint64_t gate_mix(uint64_t z);                        /* a number that looks like none of z */
uint64_t gate_next(uint64_t *from);                   /* and a row of them from one start */
uint64_t gate_other(uint64_t *from);                  /* a new value for something: often one that code singles out */
uint64_t gate_input_number(void);
uint64_t gate_rand(void);
uint64_t gate_pick(unsigned bits, const uint64_t *constants, unsigned count);
void gate_field(const char *label, const void *data, size_t size);
void gate_value(const char *label, uint64_t value);
void gate_case_begin(uint64_t index, int detail);
void gate_called(void);                               /* the inputs are done, the call starts */
void gate_case_end(uint64_t index);
void gate_done(uint64_t count);
void gate_snapshot(void);                             /* in the driver: record every global */

/* Inputs that guide.c chose. A tape is every value that was drawn for one input, in order. */
#define GATE_TAPE 768       /* values in a tape, at most */
#define GATE_KEPT 128       /* tapes, at most */
void gate_load(uint64_t count);                       /* read the tapes named by GATE_TAPES, if it is set */
void gate_quiet(void);                                /* record nothing from here on */
void gate_replay(const uint64_t *tape, unsigned length);
void gate_record(uint64_t *into, unsigned room);
unsigned gate_recorded(void);
void gate_change(uint64_t *tape, unsigned length, uint64_t *state);
/* Only in the program that looks for inputs: run one function over and over and write out what is kept. */
int gate_guide(void (*run)(void), uint64_t seed, uint64_t tries) __attribute__((weak));
void gate_options(void);                              /* read how a candidate is to be called */
uint64_t gate_argument(uint64_t value, unsigned bits);/* an argument register as this caller leaves it */
uint64_t gate_result(uint64_t raw);                   /* what the caller of a narrower function would read */
extern uint64_t gate_calls;                           /* calls to outside functions in this case */
