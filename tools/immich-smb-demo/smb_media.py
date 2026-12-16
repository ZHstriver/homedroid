"""Stream one original to SMB without using the phone's local media volume."""
from __future__ import annotations

import argparse
from contextlib import suppress
import json
from pathlib import Path
import re
import sys
from uuid import uuid4

from smb.SMBConnection import SMBConnection


_COMPONENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")


def checked_path(path: str) -> str:
    parts = path.split("/")
    if any(not _COMPONENT.fullmatch(part) or part.endswith(".") for part in parts):
        raise ValueError("SMB path contains an unsupported component")
    return "/".join(parts)


class BoundedInput:
    def __init__(self, stream, size: int | None):
        if size is not None and size <= 0:
            raise ValueError("The declared upload size must be positive")
        self.stream = stream
        self.remaining = size
        self.consumed = 0

    def read(self, count: int) -> bytes:
        if self.remaining is None:
            data = self.stream.read(count)
            self.consumed += len(data)
            return data
        if not self.remaining:
            if self.stream.read(1):
                raise ValueError("Upload exceeds its declared size")
            return b""
        data = self.stream.read(min(count, self.remaining))
        if not data:
            raise EOFError("Upload ended before its declared size")
        self.remaining -= len(data)
        self.consumed += len(data)
        return data


class SmbMedia:
    def __init__(self, client, share: str, directory: str, timeout: int = 10):
        self.client = client
        self.share = share
        self.directory = checked_path(directory)
        self.timeout = timeout

    def path(self, name: str) -> str:
        if "/" in name:
            raise ValueError("Expected a single asset name")
        return self.directory + "/" + checked_path(name)

    def staging_path(self, token: str) -> str:
        if not re.fullmatch(r"[0-9a-f]{32}", token):
            raise ValueError("Invalid staging token")
        return self.path(f"immich-stage-{token}.part")

    def stage(self, token: str, stream, size: int | None = None) -> None:
        staged = self.staging_path(token)
        source = BoundedInput(stream, size)
        try:
            self.client.storeFile(self.share, staged, source, timeout=self.timeout)
            if source.remaining or not source.consumed:
                raise EOFError("SMB did not consume a complete, non-empty upload")
            if self.client.getAttributes(self.share, staged, timeout=self.timeout).file_size != source.consumed:
                raise OSError("SMB staged file size differs from the uploaded size")
        except Exception:
            with suppress(Exception):
                self.discard(token)
            raise

    def commit(self, token: str, name: str, size: int) -> None:
        staged = self.staging_path(token)
        target = self.path(name)
        attributes = self.client.getAttributes(self.share, staged, timeout=self.timeout)
        if size <= 0 or attributes.file_size != size:
            raise OSError("SMB staged file size differs from the declared size")
        # pysmb SMB2 rename requests ReplaceIfExists=false.
        self.client.rename(self.share, staged, target, timeout=self.timeout)

    def discard(self, token: str) -> None:
        self.client.deleteFiles(self.share, self.staging_path(token), timeout=self.timeout)

    def write(self, name: str, stream, size: int) -> None:
        self.path(name)
        token = uuid4().hex
        self.stage(token, stream, size)
        try:
            self.commit(token, name, size)
        except Exception:
            with suppress(Exception):
                self.discard(token)
            raise

    def read(self, name: str, stream) -> None:
        self.client.retrieveFile(self.share, self.path(name), stream, timeout=self.timeout)

    def size(self, name: str) -> int:
        return self.client.getAttributes(self.share, self.path(name), timeout=self.timeout).file_size

    def delete(self, name: str) -> None:
        self.client.deleteFiles(self.share, self.path(name), timeout=self.timeout)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--config-file", type=Path, required=True)
    parser.add_argument("operation", choices=["put", "get", "stage", "commit", "discard", "stat", "delete"])
    parser.add_argument("name")
    parser.add_argument("--size", type=int)
    parser.add_argument("--token")
    args = parser.parse_args()
    if args.operation in {"stage", "commit", "discard"} and not args.token:
        parser.error("a staging token is required")
    if args.operation in {"put", "commit"} and (args.size is None or args.size <= 0):
        parser.error("a positive --size is required")

    config = json.loads(args.config_file.read_text(encoding="utf-8"))
    client = SMBConnection(
        config["username"], config["password"], "IMMICHPROBE", config["server_name"],
        domain=config.get("domain", ""), is_direct_tcp=True,
    )
    try:
        if not client.connect(config["host"], config.get("port", 445), timeout=8):
            raise PermissionError("SMB authentication was rejected")
        if not client.isUsingSMB2:
            raise OSError("This prototype requires SMB2")
        storage = SmbMedia(client, config["share"], config["directory"])
        if args.operation == "put":
            storage.write(args.name, sys.stdin.buffer, args.size)
        elif args.operation == "stage":
            storage.stage(args.token, sys.stdin.buffer)
        elif args.operation == "commit":
            storage.commit(args.token, args.name, args.size)
        elif args.operation == "discard":
            storage.discard(args.token)
        elif args.operation == "stat":
            print(storage.size(args.name))
        elif args.operation == "delete":
            storage.delete(args.name)
        else:
            storage.read(args.name, sys.stdout.buffer)
            sys.stdout.buffer.flush()
    finally:
        client.close()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # SMB exception details can include authentication protocol packets.
        print(f"SMB operation failed ({type(error).__name__})", file=sys.stderr)
        sys.exit(1)
