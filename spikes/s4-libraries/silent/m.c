/* The C side of deliberately wrong bindings. Each function says what it really is. */
#include <stddef.h>
#include <stdint.h>
typedef struct { uint64_t a, b, c; } m_three;
uint64_t m_second(uint64_t a, uint64_t b) { (void)a; return b; }
uint64_t m_one(uint64_t a) { return a; }
uint32_t m_narrow_result(uint64_t a) { return (uint32_t)a; }
uint64_t m_wide_result(void) { return 0x1122334455667788u; }
uint64_t m_wide_argument(uint64_t a) { return a; }
double m_double(double x) { return x + 1; }
uint64_t m_after_pointer(const uint8_t *p, uint64_t tag) { (void)p; return tag; }
uint64_t m_subtract(uint64_t a, uint64_t b) { return a - b; }
uint64_t m_sum(const m_three *p) { return p->a + p->b + p->c; }
int m_two(void) { return 2; }
typedef struct { const char *name; uint64_t x; } m_named;
_Static_assert(sizeof(m_named) == 16, "m_named");
uint64_t m_named_x(const m_named *p) { return p->x; }
