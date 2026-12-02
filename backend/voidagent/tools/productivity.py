import hashlib
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path


def extract_zip(policy, archive, destination):
    source, target = policy.workspace_path(archive), policy.workspace_path(destination)
    if target.exists():
        raise ValueError("Extraction destination must not already exist")
    with zipfile.ZipFile(source) as bundle:
        rows = bundle.infolist()
        if len(rows)>5000 or sum(row.file_size for row in rows)>250_000_000:
            raise ValueError("Archive exceeds extraction limits")
        for row in rows:
            actual = (target / row.filename).resolve()
            actual.relative_to(target)
            policy.workspace_path(str(actual))
            if row.external_attr >> 16 & 0o170000 == 0o120000:
                raise ValueError("Archive symlinks are not supported")
        target.mkdir(parents=True)
        bundle.extractall(target)
    return {"destination": str(target), "files": len(rows), "extracted": True}


def run_code(policy, path, language):
    source = policy.workspace_path(path)
    if not source.is_file():
        raise FileNotFoundError(path)
    if language == "python":
        commands = [[sys.executable, "-I", str(source)]]
    elif language in {"c", "cpp"}:
        name = "gcc" if language == "c" else "g++"
        bundled = Path(__file__).resolve().parents[3] / "toolchains" / "mingw64" / "bin" / (name + ".exe")
        compiler = str(bundled) if os.name == 'nt' and bundled.is_file() else shutil.which(name)
        if not compiler:
            raise RuntimeError("Required C/C++ compiler is not installed in VoidAgent or on PATH")
        if os.name == 'nt' and ' ' in compiler:
            # MinGW's default-manifest search breaks when its installation path contains spaces.
            import ctypes
            buffer = ctypes.create_unicode_buffer(32768)
            if ctypes.windll.kernel32.GetShortPathNameW(compiler, buffer, len(buffer)):
                compiler = buffer.value
        output = policy.workspace_path(str(source.with_suffix(".exe")))
        commands = [[compiler, str(source), "-Wall", "-Wextra", "-o", str(output)], [str(output)]]
    else:
        raise ValueError("Verified build/run currently supports Python, C, and C++")
    results = []
    for command in commands:
        result = subprocess.run(command, cwd=source.parent, capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=20,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        results.append({"argv": command, "return_code": result.returncode,
                        "stdout": result.stdout[-12000:], "stderr": result.stderr[-12000:]})
        if result.returncode:
            break
    return {"path": str(source), "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
            "commands": results, "return_code": results[-1]["return_code"]}
