"""Check the staged tree without printing credential values."""

import os
import re
import subprocess
from pathlib import Path, PurePosixPath

PLACEHOLDER = ".env.example"
KEY_ASSIGNMENT = re.compile(
    r"(?m)^[ \t]*(?:export[ \t]+)?YANDEX_API_KEY[ \t]*=[ \t]*(.*)$"
)


def git(*args, check=False, **kwargs):
    return subprocess.run(["git", *args], check=check, capture_output=True, **kwargs)


def local_keys():
    key_values = {os.getenv("YANDEX_API_KEY", "").strip()}
    dotenv = Path(".env")
    if dotenv.is_file():
        for assignment in KEY_ASSIGNMENT.findall(
            dotenv.read_text(encoding="utf-8-sig")
        ):
            key_values.add(assignment.strip().strip("'\""))
    return sorted(key for key in key_values if key)


def main():
    tracked = (
        git("ls-files", "-z", check=True).stdout.decode(errors="replace").split("\0")
    )
    for path in filter(None, tracked):
        name = PurePosixPath(path).name
        if path != PLACEHOLDER and (
            name == ".env"
            or name.startswith(".env.")
            or name.endswith(".env")
            or ".env." in name
        ):
            print(
                "Local environment file is staged. Remove it from the index before committing."
            )
            return 1

    if PLACEHOLDER in tracked:
        example = git("show", f":{PLACEHOLDER}", check=True).stdout.decode()
        if any(value.strip() for value in KEY_ASSIGNMENT.findall(example)):
            print("Leave YANDEX_API_KEY empty in the tracked environment template.")
            return 1

    keys = local_keys()
    if not keys:
        return 0
    # Send literal patterns over stdin so keys stay out of process arguments.
    result = git(
        "grep", "--cached", "-l", "-F", "-f", "-", input="\n".join(keys).encode()
    )
    if result.returncode == 0:
        print(
            "A local Yandex API key appears in the staged tree. Remove it before committing."
        )
        return 1
    if result.returncode != 1:
        print("Git could not check the staged tree for the local Yandex API key.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
