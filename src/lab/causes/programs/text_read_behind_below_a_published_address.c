// A constant text is handed to a function that keeps it below the address it lets get out, and what reads it from there
// goes beyond the zero, into the rest of the structure. A caller that believes nothing is read through the argument
// copies the text alone.
// The decompiler was silently wrong here, in the stripped builds, when it thought the address reaches upward only.
#include <stdio.h>
struct rec { char name[8]; long more; };
static const struct rec one = {"value", 7};
const char *const *volatile held_past;
__attribute__((noinline)) long from_past(void) { const struct rec *r = (const struct rec *)held_past[-1]; return r->name[0] * 1000 + r->more; }
__attribute__((noinline)) long reads_past(const char *p) { const char *s[3]; s[0] = 0; s[1] = p; s[2] = 0; held_past = &s[2]; long r = from_past(); held_past = 0; return r; }
__attribute__((noinline)) long asks_past(long x) { return reads_past(one.name) + x; }
int main(void) { for (long x = -2; x < 4; x++) printf("%ld\n", asks_past(x)); return 0; }
