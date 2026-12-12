"""Private, read-only x86-64 runtime for the publisher's 1.6.1 Linux executable."""
import subprocess as sp
import tarfile

if __package__:
    from . import fetch
else:
    import fetch


def export(root):
    root.mkdir()
    prefix = root / "amd64"
    for sha, _, path in fetch.packages("compat"):
        deb = fetch.CACHE / path
        if fetch.digest(deb) != sha:
            raise ValueError(f"Bad runtime input: {deb.name}")
        emulator = deb.name.startswith("qemu-user_")
        with sp.Popen(["bsdtar", "-xOf", str(deb), "data.tar.*"], stdout=sp.PIPE) as archive:
            with archive.stdout, tarfile.open(fileobj=archive.stdout, mode="r|*") as tf:
                for member in tf:
                    name = member.name.removeprefix("./")
                    if name.startswith("usr/share/doc/") and name.endswith("/copyright"):
                        tf.extract(member, prefix, filter="data")
                    elif emulator and name == "usr/bin/qemu-x86_64":
                        tf.extract(member, root, filter="data")
                    elif (not emulator and name.startswith(("usr/lib/x86_64-linux-gnu/", "usr/lib64/"))
                          and ".so" in name and not member.isdir()):
                        tf.extract(member, prefix, filter="data")
            if archive.wait():
                raise RuntimeError(f"Extraction failed for {deb.name}")
    (prefix / "lib64").symlink_to("usr/lib64")
    (prefix / "lib").symlink_to("usr/lib")
    for path in (root / "usr/bin/qemu-x86_64", prefix / "lib64/ld-linux-x86-64.so.2"):
        if not path.is_file():
            raise ValueError(f"Missing compatibility runtime file: {path.name}")
    (root / "usr/bin/qemu-x86_64").chmod(0o755)
