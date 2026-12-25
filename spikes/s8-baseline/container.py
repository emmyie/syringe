#!/usr/bin/env python3
"""Build the pinned tool image once and run commands in it."""
import hashlib, json, pathlib, subprocess, sys

HERE = pathlib.Path(__file__).resolve().parent
PINS = json.loads((HERE / "images.json").read_text())


def image():
    """The tag names the contents: a changed pin or Containerfile builds a new image."""
    text = (HERE / "container" / "Containerfile").read_bytes() + (HERE / "images.json").read_bytes()
    tag = "localhost/syringe-s8:" + hashlib.sha256(text).hexdigest()[:16]
    if subprocess.run(["podman", "image", "exists", tag]).returncode != 0:
        print(f"building {tag}", file=sys.stderr)
        subprocess.run(["podman", "build", "-q", "-t", tag,
                        "--build-arg", f"BASE={PINS['base']}",
                        "--build-arg", f"SNAPSHOT={PINS['debian_snapshot']}",
                        str(HERE / "container")], check=True, stdout=sys.stderr)
    return tag


def run(args, mounts, timeout=1800):
    """Run in a fresh container without network. mounts: (host path, container path, 'ro'|'rw')."""
    cmd = ["podman", "run", "--rm", "--network=none"]
    for host, inside, mode in mounts:
        cmd += ["-v", f"{host}:{inside}:{mode}"]
    # `timeout` inside the container ends the work even if the podman client is killed.
    return subprocess.run(cmd + [image(), "timeout", "-k", "10", str(timeout), *args],
                          capture_output=True, text=True, timeout=timeout + 60)


if __name__ == "__main__":
    print(image())
