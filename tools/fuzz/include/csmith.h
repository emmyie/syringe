#pragma once
/* In place of Csmith's runtime header: only its arithmetic without undefined behaviour. main() is made anew. */
#include <stdint.h>
#include <limits.h>
#define STATIC static inline
#define FUNC_NAME(x) (safe_##x)
#define UNDEFINED(x) (x)
#define LOG_INDEX
#define LOG_EXEC
#include "safe_math.h"
