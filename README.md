# Syringe

A decompiler in [Blood](https://github.com/anomalyco/blood): it will open a compiled program and show it as readable C, next to the disassembly, the control-flow graph and the raw bytes. Planned: a native desktop app, an MCP server for AI tools, and plugins.

**There is nothing to use yet.** The project is at the stage of small experiments in `spikes/`, which test whether the risky parts of the plan work at all. They are throwaway code.

First targets: x86-64 Linux programs, ARM64 Linux programs, and x86-64 Windows programs.

## Set up

You need x86-64 Linux, Python 3.12 or newer, and Clang 19 or newer.

```sh
python3 tools/setup.py
. .tools/env.sh
```

This downloads the pinned Blood compiler and the graphics library its UI needs, checks their hashes, and puts everything in `.tools/`. Nothing is installed system-wide. Build results are cached in `~/.cache/syringe`.

To look for newer versions of the pinned tools, and to update and test them:

```sh
python3 tools/deps.py check
python3 tools/deps.py update
```

## Licence

[MIT](LICENSE)
