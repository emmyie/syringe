"""Run a command that is not trusted: no network, no writing outside one temporary folder, limits on time and memory.

Built on bubblewrap (unprivileged user namespaces) and prlimit. If bubblewrap does not work, nothing runs:
there is no unprotected fallback.
"""
import dataclasses
import os
import pathlib
import signal
import subprocess
import tempfile

from .common import OwnFault


@dataclasses.dataclass
class Limits:
    cpu_s: int
    wall_s: int
    memory_mb: int | None  # None: no address-space limit (the sanitizers need one that is off)
    processes: int = 64
    output_mb: int = 16


@dataclasses.dataclass
class Result:
    code: int
    stdout: bytes
    stderr: bytes
    timed_out: bool


def _system_binds():
    args = ["--ro-bind", "/usr", "/usr"]
    for path in ("/bin", "/sbin", "/lib", "/lib64", "/lib32"):
        if os.path.islink(path):
            args += ["--symlink", os.readlink(path), path]
        elif os.path.isdir(path):
            args += ["--ro-bind", path, path]
    for path in ("/etc/ld.so.cache", "/etc/alternatives"):
        if os.path.exists(path):
            args += ["--ro-bind", path, path]
    return args


SYSTEM_BINDS = _system_binds()
NOTHING = ["/usr/bin/true"]


def run(argv, *, limits, read_only=(), writable=(), cwd="/tmp", env=None):
    """Run argv inside the sandbox. read_only and writable are (host path, path inside) pairs."""
    command = ["bwrap", "--unshare-all", "--unshare-user", "--disable-userns", "--die-with-parent", "--new-session",
               "--clearenv", *SYSTEM_BINDS, "--proc", "/proc", "--dev", "/dev",
               "--size", str(256 << 20), "--tmpfs", "/tmp"]
    for host, inside in read_only:
        command += ["--ro-bind", str(host), str(inside)]
    for host, inside in writable:
        command += ["--bind", str(host), str(inside)]
    # The root of the sandbox is a temporary file system of its own. Close it too, after the mounts exist.
    command += ["--remount-ro", "/", "--chdir", str(cwd)]
    for key, value in {"PATH": "/usr/bin", "TMPDIR": "/tmp", "HOME": "/tmp", "LC_ALL": "C", **(env or {})}.items():
        command += ["--setenv", key, value]
    command += ["prlimit", f"--cpu={limits.cpu_s}:{limits.cpu_s + 1}", f"--nproc={limits.processes}", "--core=0",
                f"--fsize={limits.output_mb << 20}"]
    if limits.memory_mb is not None:
        command.append(f"--as={limits.memory_mb << 20}")
    command += ["--", *map(str, argv)]

    # Output goes to files, so the file-size limit also bounds what a process can print.
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        try:
            process = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=out, stderr=err,
                                       start_new_session=True, close_fds=True)
        except OSError as error:
            raise OwnFault(f"cannot start bubblewrap: {error}") from error
        timed_out = False
        try:
            code = process.wait(timeout=limits.wall_s)
        except subprocess.TimeoutExpired:
            timed_out = True
        finally:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGKILL)
                code = process.wait()
        out.seek(0)
        err.seek(0)
        stdout, stderr = out.read(limits.output_mb << 20), err.read(1 << 16)
    if stderr.startswith(b"bwrap:") and (argv == NOTHING or run(NOTHING, limits=limits, read_only=read_only,
                                                                writable=writable, cwd=cwd, env=env).code != 0):
        # A program that is run can write the same words: only if nothing at all can be run in these walls is it
        # the sandbox that failed.
        raise OwnFault(f"the sandbox could not be set up: {stderr.decode(errors='replace').strip()}")
    # 128 + SIGXCPU: the CPU limit. 128 + SIGKILL after the hard limit looks the same as any other kill.
    if code == 128 + signal.SIGXCPU:
        timed_out = True
    return Result(code, stdout, stderr, timed_out)


def self_test(scratch):
    """Prove that the walls are there, on this machine, before anything untrusted runs."""
    scratch = pathlib.Path(scratch)
    secret = scratch / "secret"
    secret.write_text("x")
    probe = ("import socket,os,sys\n"
             "bad=[]\n"
             "try:\n s=socket.socket(); s.settimeout(1); s.connect(('1.1.1.1',53)); bad.append('network')\n"
             "except OSError: pass\n"
             "for p in ['/usr/gate-probe','/gate-probe']:\n"
             " try:\n  open(p,'w').close(); bad.append('write '+p)\n"
             " except OSError: pass\n"
             f"if os.path.exists({str(secret)!r}): bad.append('sees host files')\n"
             "if os.path.exists('/home') and os.listdir('/home'): bad.append('sees /home')\n"
             "print(','.join(bad) or 'closed')\n")
    result = run(["/usr/bin/python3", "-I", "-c", probe], limits=Limits(cpu_s=10, wall_s=30, memory_mb=1024))
    if result.code != 0 or result.stdout.strip() != b"closed":
        raise OwnFault(f"the sandbox is not closed: {result.stdout!r} {result.stderr!r}")
