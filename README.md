# Syringe

A decompiler in [Blood](https://github.com/anomalyco/blood): it opens a compiled program and shows it as C, next to the disassembly. It has a desktop window, a command line and an MCP server for AI tools. Plugins, a graph view and a view of the raw bytes are planned.

**This is an early version, and most of the work is ahead.** It reads x86-64 Linux programs. Some functions it refuses, among them all that calculate with floating-point numbers, and it says why each time. Do not rely on its C yet: it can be wrong. Where Syringe knows that something is doubtful, it says so in a warning.

Planned next: ARM64 Linux programs and x86-64 Windows programs.

## Set up

You need x86-64 Linux, Python 3.12 or newer, and Clang 19 or newer.

```sh
python3 tools/setup.py
. .tools/env.sh
python3 tools/build.py build syringe window
```

The first command downloads the pinned Blood compiler and the graphics library its UI needs, checks their hashes, and puts everything in `.tools/`. Nothing is installed system-wide. Build results are cached in `~/.cache/syringe`.

## Use

```sh
build/bin/window PROGRAM                     # the desktop window
build/bin/syringe functions PROGRAM          # what functions there are
build/bin/syringe decompile PROGRAM main     # one function, by name or address
build/bin/syringe mcp                        # the MCP server, on standard input and output
```

## What it takes for granted

Machine code says less than the source did. Where Syringe cannot know what was meant, it warns. In four cases it decides without a warning:

- **Arrays.** An address that is exactly the start of a named array or variable means that one, not the end of its neighbour.
- **Indexes.** A parameter, a result or a loaded value that is used as an index is one: the program does not rely on it wrapping around.
- **Callers.** A function's result is as wide as its callers use it, and `void` if none does. A caller can be missed if it is hidden behind data in the code, or if hand-written code puts the function's address together in several steps.
- **Libraries.** A library that is given the address of one of the program's functions does not use a second part of that function's result.

For a program that breaks one of these, the C can be wrong without a warning.

## Test

```sh
python3 tools/build.py check
python3 tools/build.py test
python3 tools/build.py test window            # opens windows of its own
```

`gate/` holds the judge: it makes new C programs, compiles them with GCC and Clang, has Syringe decompile them, compiles the result and runs it against the original. Whoever works on the engine does not look at those programs.

To look for newer versions of the pinned tools, and to update and test them:

```sh
python3 tools/deps.py check
python3 tools/deps.py update
```

## Licence

[MIT](LICENSE)
