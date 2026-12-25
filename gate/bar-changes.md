# Decisions about bars

A gate fails unless somebody has decided on its bars. There is one line here for the first decision on a gate:

    - new-gate: GATE HASH why, and who decided

and one for every change of its bars after that:

    - bar-change: GATE OLDHASH NEWHASH why, and who decided

`python3 gate/run.py bars gate/gates/NAME.json` prints the current hash.

## Entries

- new-gate: selftest ff51043bd74c59f8 a gate for checking the judge itself; its bars decide nothing about an engine
- new-gate: selftest-quick b09dc84e6bc76bb0 a gate for checking the judge itself; its bars decide nothing about an engine
- new-gate: selftest-tiny 9928469bb03e1281 a gate for checking the judge itself; its bars decide nothing about an engine
- new-gate: phase1 c43d60058c5ddf4d decided by the project's owner before any engine existed
