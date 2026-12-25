#!/usr/bin/env python3
"""Time and peak memory of the libdwarf reader on the two largest inputs."""
import os, pathlib, resource, subprocess, sys, time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import run_dw

out = run_dw.OUT
inputs = [("libdwarf built with GCC, -O2", run_dw.FIX / "big-gcc-x86_64-dwarf5-O2/libdwarf-fixture.so")]
binary = out / "corpus/bash-amd64/usr/bin/bash"
inputs.append(("Debian bash debug file", run_dw.build_id_debug(out / "corpus/bash-dbgsym-amd64", binary)))
env = dict(os.environ, LD_LIBRARY_PATH=str(out / "dw/vendor/lib"))
for label, path in inputs:
    start = time.time()
    records = subprocess.run([str(out / "dw/s7dw"), "dump", str(path)], capture_output=True, env=env,
                             check=True).stdout.count(b"\n")
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss // 1024
    print(f"{label}: {path.stat().st_size / 1e6:.1f} MB file, {records} records, {time.time() - start:.2f} s "
          f"(with printing), peak memory so far {peak} MB")
