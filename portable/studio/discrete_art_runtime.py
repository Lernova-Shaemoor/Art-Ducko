#!/usr/bin/env python3
"""Prepare and invoke the released Art Ducko Brush in an isolated workspace target."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys
import tempfile
import urllib.request

PINS = {"Pillow": "12.3.0", "pyte": "0.8.2", "wcwidth": "0.9.4"}
# Exact PyPI wheel metadata checked 2026-11-07. Never resolve dynamic latest.
WHEELS = [
    ("pillow-12.3.0-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl",
     "https://files.pythonhosted.org/packages/84/21/a35af28dcc61f37ed850a2d64c65c701321dfbf25085e469d5559360cbbf/",
     "78cb2c6865a35ab8ff8b75fd122f6033b92a62c82801110e48ddd6c936a45d91", 6940830),
    ("pyte-0.8.2-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/59/d0/bb522283b90853afbf506cd5b71c650cf708829914efd0003d615cf426cd/",
     "85db42a35798a5aafa96ac4d8da78b090b2c933248819157fc0e6f78876a0135", 31627),
    ("wcwidth-0.9.4-py3-none-any.whl",
     "https://files.pythonhosted.org/packages/6f/0c/309b1813b230d1dbbd6f2c2ab2bb21ef68992358977605d9ef289bbfedcc/",
     "901eace6d2dd25ebb917d0ce5db18e5c537e1504c905cf32f0d006c12098b05d", 301806),
]
REQUIREMENTS = "".join(f"{name}=={version} --hash=sha256:{wheel[2]}\n"
                       for (name, version), wheel in zip(PINS.items(), WHEELS))
COMMANDS = ("doctor", "new", "inspect", "edit", "export", "convert-png", "compare")


def require(value, message):
    if not value:
        raise ValueError(message)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_module():
    path = Path(__file__).resolve().with_name("discrete_art.py")
    require(path.is_file(), "materialize both complete modules from the installed Reference")
    return path


def host_check():
    require(platform.system() == "Linux" and platform.machine() == "x86_64"
            and sys.version_info[:2] == (3, 12), "qualified runtime requires Linux x86_64 / Python 3.12")


def inventory(site):
    files = {}
    for path in sorted(site.rglob("*")):
        require(not path.is_symlink(), "runtime contains a symbolic link")
        if path.is_file() and "__pycache__" not in path.parts:
            files[path.relative_to(site).as_posix()] = sha(path)
    require(bool(files), "runtime dependencies are empty")
    return files


def invoke(root, arguments, timeout=120):
    module = source_module()
    # -I drops inherited PYTHONPATH/current-directory imports; the pinned target
    # is first. No project-specific script, shell expression or eval payload.
    code = ("import sys; sys.path.insert(0,sys.argv.pop(1)); "
            "sys.path.insert(1,sys.argv.pop(1)); import discrete_art; "
            "sys.argv[0]='discrete_art.py'; raise SystemExit(discrete_art.main())")
    return subprocess.run([sys.executable, "-I", "-B", "-c", code, str(root/"site"),
                           str(module.parent), *arguments], capture_output=True,
                          text=True, timeout=timeout)


def probe(root):
    result = invoke(root, ["doctor"], timeout=30)
    require(result.returncode == 0, "Brush preflight failed: " + result.stderr[-2000:])
    report = json.loads(result.stdout)
    require(report.get("ready") and report.get("versions") == PINS,
            "runtime versions do not match this release")
    return report


def check(root):
    host_check()
    root = Path(root).resolve()
    receipt = json.loads((root/"runtime.json").read_text())
    require(receipt.get("schema") == "art-ducko.discrete-runtime/v1" and receipt.get("versions") == PINS,
            "unsupported runtime receipt")
    require(receipt.get("requirements_sha256") == hashlib.sha256(REQUIREMENTS.encode()).hexdigest(),
            "runtime dependency recipe changed")
    require(receipt.get("module_sha256") == sha(source_module()), "Brush module changed; prepare a new runtime")
    require(receipt.get("files") == inventory(root/"site"), "runtime dependency bytes changed")
    return {"runtime": str(root), "module_sha256": receipt["module_sha256"], **probe(root)}


def prepare(root, wheelhouse=None):
    host_check()
    root = Path(root).resolve()
    source_module()
    if root.exists():
        return check(root)
    require(root.parent.is_dir(), "runtime parent must exist")
    with tempfile.TemporaryDirectory(prefix=".art-ducko-runtime-", dir=root.parent) as tmp:
        stage = Path(tmp)/"runtime"; stage.mkdir()
        wheels = stage/"wheels"; wheels.mkdir()
        for name, base, expected, size in WHEELS:
            target = wheels/name
            if wheelhouse is not None:
                supplied = Path(wheelhouse)/name
                require(supplied.stat().st_size == size and sha(supplied) == expected,
                        "supplied wheel integrity failed: " + name)
                target.write_bytes(supplied.read_bytes())
            else:
                with urllib.request.urlopen(base+name, timeout=45) as response, target.open("xb") as out:
                    total = 0
                    while chunk := response.read(1024*1024):
                        total += len(chunk)
                        require(total <= size, "wheel exceeds pinned size: " + name)
                        out.write(chunk)
            require(target.stat().st_size == size and sha(target) == expected,
                    "wheel integrity failed: " + name)
        req = stage/"requirements.txt"; req.write_text(REQUIREMENTS)
        result = subprocess.run([sys.executable, "-I", "-m", "pip", "--isolated",
            "--disable-pip-version-check", "install", "--no-index", "--find-links", str(wheels),
            "--require-hashes", "--only-binary=:all:", "--no-deps", "--no-compile",
            "--target", str(stage/"site"), "-r", str(req)],
            capture_output=True, text=True, timeout=180)
        (stage/"prepare.log").write_text(result.stdout+result.stderr)
        require(result.returncode == 0, "pinned dependency preparation failed: " + result.stderr[-2000:])
        receipt = {"schema": "art-ducko.discrete-runtime/v1", "versions": PINS,
                   "module_sha256": sha(source_module()),
                   "requirements_sha256": hashlib.sha256(REQUIREMENTS.encode()).hexdigest(),
                   "files": inventory(stage/"site")}
        (stage/"runtime.json").write_text(json.dumps(receipt, indent=2)+"\n")
        check(stage)
        # Existing work is never overwritten; concurrent same-destination setup fails.
        root.mkdir()
        try:
            for child in stage.iterdir():
                child.rename(root/child.name)
        except Exception:
            import shutil
            shutil.rmtree(root)
            raise
    return check(root)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("prepare"); p.add_argument("root"); p.add_argument("--wheels")
    p = sub.add_parser("check"); p.add_argument("root")
    p = sub.add_parser("run"); p.add_argument("root"); p.add_argument("arguments", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            print(json.dumps(prepare(args.root, args.wheels), indent=2))
        elif args.command == "check":
            print(json.dumps(check(args.root), indent=2))
        else:
            require(args.arguments and args.arguments[0] in COMMANDS, "unsupported Brush command")
            root = Path(args.root).resolve(); check(root)
            result = invoke(root, args.arguments)
            sys.stdout.write(result.stdout); sys.stderr.write(result.stderr)
            return result.returncode
        return 0
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        parser.exit(2, "discrete-art-runtime: " + str(exc) + "\n")


if __name__ == "__main__":
    raise SystemExit(main())
