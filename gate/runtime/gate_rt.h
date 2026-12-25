/* What the driver and the observers of a test program share. */
#include <stddef.h>
#include <stdint.h>

void gate_object(const void *base, size_t size);      /* something a pointer may point into */
uint64_t gate_normal(const void *p);                  /* a pointer as (object, offset), the same in every build */
void gate_seed(uint64_t seed);
uint64_t gate_rand(void);
uint64_t gate_pick(unsigned bits, const uint64_t *constants, unsigned count);
void gate_field(const char *label, const void *data, size_t size);
void gate_value(const char *label, uint64_t value);
void gate_case_begin(uint64_t index, int detail);
void gate_called(void);                               /* the inputs are done, the call starts */
void gate_case_end(uint64_t index);
void gate_done(uint64_t count);
void gate_snapshot(void);                             /* in the driver: record every global */
void gate_options(void);                              /* read how a candidate is to be called */
uint64_t gate_argument(uint64_t value, unsigned bits);/* an argument register as this caller leaves it */
uint64_t gate_result(uint64_t raw);                   /* what the caller of a narrower function would read */
extern uint64_t gate_calls;                           /* calls to outside functions in this case */
