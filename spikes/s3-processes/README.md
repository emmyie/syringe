# S3: one host process, sixteen disposable workers

An experiment, not part of the program. It tries the process design before
anything is built on it, with a made-up analysis standing in for decompiling.

- **Host:** the only writer. It takes commands on a Unix socket and publishes
  the program index to the workers as numbered snapshots in shared memory (flat
  segments, offsets instead of pointers, only changed segments written again).
  Its loop waits for no disk and no other process: the log is synced on one
  thread, workers are started on another, and the dead are collected without
  waiting.
- **Workers:** one job at a time, snapshot mapped read-only, memory limited by
  `setrlimit`. A result comes back with the values it relied on; the host checks
  everything and runs the job again if a value has changed.
- **Order:** bottom of the call graph up. For functions that call each other in
  a circle, each one's own work is a part of a job of its own and is cached; one
  more job per circle only combines the results.

## Two replies to a command

- **"Accepted"**, at once: the command has its number in the log and is applied.
- **"On disk"**: every command up to a number is synced. Nothing said to be on
  disk is ever lost.

An answer to a query says up to which command it shows the project, and up to
which command that is on disk. Each run of the host has a random number, written
to the log ahead of its first command; after a crash, any later host says how far
that run's commands survived, so a client knows exactly which accepted commands
are gone. The 100 ms limit applies to "accepted" and to queries. The time to "on
disk" depends on the disk and is only reported.

## Run it

Needs Linux, Blood, Python 3 and `strace`. No root.

    ./check.sh --quick    # under two minutes
    ./check.sh            # 10,000 worker deaths, 1,000 host kills, larger programs; about 25 minutes

Exit status 0 means every check passed and every planted fault was caught. One
stage alone: `./check.sh --quick --only memory` (results, changes, replies,
slowdeaths, segments, starve, deaths, hostkill, fsync, memory, speed, split,
latency, scale, orders, plants). `S3_RUNS=DIR` puts the command logs of the tests
in another folder, which decides what disk they are synced to. Each run first and
last prints how slow that disk is.

## The made-up analysis

Each function has a seed, some flags, its own argument count and clobbered
registers, and a list of calls. Each call carries a count of arguments already
set and a mask of registers that matter after it. An answer only moves up:
unknown, then a value, then "conflict". Each new answer is the join of the old
one and what the callees say now, so there is one least solution and the order of
work cannot show.

- **Clobbers:** its own, plus those of each callee under that call's mask.
- **Argument count:** from every callee whose count is known; two that differ
  are a conflict.
- **Returns or not:** decided by its flag, else by its first call.
- **Own work** (what stands in for decompiling): a digest of the function's
  record and of the argument counts it assumed for its callees. It is done again
  when either changes.
- **Type:** the digest mixed with each callee's type; two that differ are a
  conflict.

A group is solved with a worklist, limited to 4,096 evaluations per member, more
than its answers can ever change. A group that reaches the limit is given up as a
whole and marked. A function that brought its worker down three times is set
aside with a cautious answer; the rest of its circle is still analysed. When
combining shows that a member assumed something else than is now true, that
member's own work is done again, in parallel like the first time, and the circle
is combined again.

A worker counts as hung only when it has stayed silent and then used processor
time without a word, or has used far more processor time than its job should
take. Wall-clock silence alone killed healthy workers on a loaded machine. A
long wall-clock limit catches one that is asleep.

`harness/model.py` is the same rules written a second time, sharing no code. The
program's final answers must equal its answers byte for byte.

## Planted faults

The same binary with `plant=N` is broken on purpose, and the check must notice:
saying "on disk" before writing; saying it without syncing; a restarted host
saying it without syncing what it replayed; accepting a result whose inputs
changed; keeping a function's own work after its inputs changed; answers that
depend on the order; blaming a death on the wrong job; letting a waiting job
starve; publishing every segment again; workers copying the snapshot; promoting a
waiting job before the functions it calls have any answer; and waiting on the
main loop for a killed worker to die.

The power failure in these tests is emulated: the host notes how much of the log
it has synced, and the test cuts off some or all of the rest before the next
start.

## What came out

### Second round: passed

The pass mark as it now stands: 100 ms applies to "accepted" and to queries, not
to the disk. The full run passed every check and caught all 12 planted faults, on
a machine with 8 cores (16 threads) that other work was using.

| | |
|---|---|
| Worker deaths with 16 jobs running | 10,422 (10,230 took a job with them); wrong blame 0 |
| Host killed with `kill -9`, each with a power failure's loss | 1,000 times plus 160 at chosen points; nothing said to be on disk was lost, and every lost accepted command was reported as lost |
| Slowest query / "accepted" during the 10,000 deaths | 32 ms / 7 ms |
| Slowest "on disk" then | 318 ms, with a slowest sync of 315 ms |
| Solvers, orders, 1 and 16 workers, five circle shapes | answers byte-identical |
| Memory | 204 KB private per worker; 221 KB more in total for each extra worker |

At 0.43 ms of work a function, the circle of 5,000 alone took 4.1 s with one
worker and 0.43 s with sixteen (2.0 s when the circle is a single job). The
speed-up moves with what else the machine is doing: between 6.5 and 12.8 times
over the day. After a change to one function of the circle that alters nothing
its callers assumed, only that function is done again (5 ms to settle). When a
change outside alters what every member assumed, combining finds it, all 5,001
are done again and the circle is combined a second time (465 ms). The first
analysis does that too: each member's own work runs twice.

The stall seen in the first round was reproduced: the main loop waited in
`waitpid` for a killed, low-priority worker to get a processor to die on. With 64
busy processes added, queries took up to 569 ms before the change and 92 and
100 ms after it, in two runs. That is at the limit: under such a load the host
itself waits for a processor.

Not met at a larger size: with 560,000 functions a change in the call graph
regroups everything on the main loop and queries took up to 300 ms.

### First round, as it was: not passed

**One clause of the pass mark was not met: a confirmation could take longer than
100 ms.** A command was then confirmed only once it was on disk, and one sync
sometimes took much longer than that: 400 ms in the last full run, 1.6 s in an
earlier one. Everything else passed: 10,497 worker deaths with wrong blame 0,
1,120 host kills with nothing confirmed lost, byte-identical results, all 8
planted faults of that time. A circle was one job, done in rounds in a fixed
order, so its answers were only repeatable because the order was. One query was
once answered after 761 ms, cause then unknown. One fault of that round was found
in the second: a restarted host took what it replayed for synced without syncing
it.

## Limits of the experiment

The analysis is made up, and in its large circle almost every argument count and
type ends as a conflict. Workers are not sandboxed: the host checks what comes
through the socket, but a taken-over worker running as the same user could still
touch the host's files. A wrong but well-formed answer cannot be detected. Power
failure is emulated by cutting the log, not by cutting power, and says nothing
about a disk that ignores syncs. The combining of one circle runs on one
processor. Linux only.
