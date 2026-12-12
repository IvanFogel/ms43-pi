#!/usr/bin/env python3
"""Stage a signed MS43 Pi update over local SSH or manage the current trial."""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import secrets
import subprocess as sp
import sys

KIT = Path(__file__).resolve().parents[1]
NAME = "MS43-Pi.ms43"
LOADER = "/boot/firmware/MS43UP.PY"
ACTIONS = ("stage", "status", "reboot", "confirm", "rollback", "cancel")


def package(source=None, kit=KIT):
    path = (source or kit / NAME).resolve()
    if not path.is_file() or not 75 < path.stat().st_size <= 8 << 20:
        raise ValueError("Choose a signed .ms43 update file (up to 8 MiB)")
    payload = path.read_bytes()
    if not payload.startswith(b"MS43PI-APP\x01"):
        raise ValueError("Unexpected update file format")
    digest = hashlib.sha256(payload).hexdigest()
    if source is None and json.loads((kit / "image.json").read_text())["updateSha256"] != digest:
        raise ValueError("Update file differs from the kit manifest")
    return path, digest


def run(address, port, hosts, action, source):
    if not 1 <= port <= 65535 or action not in ACTIONS or (source and action != "stage"):
        raise ValueError("Invalid port, action or --package combination")
    ip = ipaddress.IPv4Address(address)
    if ip.is_multicast or ip.is_unspecified or int(ip) == 0xffffffff:
        raise ValueError("Enter the Pi's Ethernet or Wi-Fi IPv4 address")
    target = "ms43pi@" + str(ip)
    # Pass a single, explicit command to SSH. No user-supplied paths enter the remote shell.
    options = ["-F", "none", "-o", "ConnectTimeout=30", "-o", "HostKeyAlgorithms=ssh-ed25519",
               "-o", "ForwardAgent=no", "-o", "ClearAllForwardings=yes"]
    if hosts is not None:
        if not hosts.is_file():
            raise ValueError("Missing known-hosts file")
        path = str(hosts.resolve()).replace(os.sep, "/")
        if any(c in path for c in '"\r\n%$'):
            raise ValueError("Use a simpler path for the known-hosts file")
        options += ["-o", 'UserKnownHostsFile="' + path + '"', "-o", "GlobalKnownHostsFile=none",
                    "-o", "StrictHostKeyChecking=yes"]
    else:
        print("Check the SSH fingerprint in Android Settings before trusting a new host.", flush=True)
        options += ["-o", "StrictHostKeyChecking=ask"]
    command = f"sudo -- /usr/bin/python3 -I -B {LOADER} {action}"
    if action == "stage":
        path, digest = package(source)
        token = secrets.token_hex(16)
        print(f"Sending {path.name} ({path.stat().st_size:,} bytes) to {ip} for verification.", flush=True)
        sp.run(["scp", "-P", str(port), *options, str(path), target + ":.ms43-upload-" + token], check=True)
        command += f" {token} {digest}"
    sp.run(["ssh", "-tt", "-p", str(port), *options, target, command], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("address", help="Pi's Ethernet or Wi-Fi IPv4 address from Android Settings")
    parser.add_argument("--port", type=int, default=22, help="SSH port (default 22)")
    parser.add_argument("--known-hosts", type=Path, help="Require a pinned OpenSSH known_hosts file")
    parser.add_argument("--package", type=Path, help=f"Signed update (default {NAME} in this kit)")
    flags = parser.add_mutually_exclusive_group()
    for name, description in zip(ACTIONS, (
            "upload and verify the update, without rebooting (default)", "show installed and staged versions",
            "restart the Pi if the logger and desktop are idle",
            "keep the trial that is currently running", "stage the previous confirmed version",
            "discard a pending update before its first boot")):
        flags.add_argument("--" + name, action="store_const", const=name, dest="action", help=description)
    args = parser.parse_args()
    run(args.address, args.port, args.known_hosts, args.action or "stage", args.package)


if __name__ == "__main__":
    try:
        main()
    except sp.CalledProcessError as exc:
        sys.exit(f"{exc.cmd[0]} returned {exc.returncode}. Check the Pi with --status before trying again.")
    except (OSError, KeyError, ValueError) as exc:
        sys.exit("MS43 Pi update failed: " + str(exc))
