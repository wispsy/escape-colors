"""Verify the wheel and source archive in isolated, clean installations."""

import argparse
from email.parser import BytesParser
import hashlib
import json
import zipfile
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib


ROOT = Path(__file__).resolve().parents[1]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]


def run(*args: str, cwd: Path) -> None:
    subprocess.run(args, check=True, cwd=cwd)


def verify_wheel(wheel: Path, work: Path) -> None:
    work.mkdir()
    environment = work / "environment"
    run(sys.executable, "-m", "venv", str(environment), cwd=work)
    python = environment / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    run(str(python), "-m", "pip", "--isolated", "install", "--no-index", "--no-deps", str(wheel), cwd=work)
    shutil.copytree(ROOT / "tests", work / "tests", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(ROOT / "tools", work / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(ROOT / "README.md", work / "README.md")
    run(str(python), "-I", str(work / "tools/review_source.py"), "--root", str(ROOT), cwd=work)
    run(str(python), "-I", "-c", """
import importlib.metadata
from pathlib import Path
import sys
import escape_colors
assert 'site-packages' in Path(escape_colors.__file__).parts, escape_colors.__file__
assert importlib.metadata.version('escape-colors') == sys.argv[1]
reqs = importlib.metadata.requires('escape-colors') or []
assert not [r for r in reqs if 'extra ==' not in r], f'Unexpected runtime dependencies: {reqs}'
assert not any('git+' in r for r in reqs), reqs
assert not {'astree', 'parse_md'}.intersection(sys.modules)
""", VERSION, cwd=work)
    run(str(python), "-I", "-m", "unittest", "discover", "-s", str(work / "tests"), "-q", cwd=work)
    subprocess.run([str(python), "-I", "-X", "utf8", str(ROOT / "examples/basic.py")], cwd=work,
                   check=True, capture_output=True, encoding="utf-8")
    subprocess.run([str(python), "-I", "-X", "utf8", str(ROOT / "examples/syntax_highlighting.py")], cwd=work,
                   check=True, capture_output=True, encoding="utf-8")
    # Provision optional registry versions selected by the development lock.
    run(str(python), "-m", "pip", "--isolated", "install", "--index-url", "https://pypi.org/simple/",
        "--only-binary=:all:", "--require-hashes", "-r", str(ROOT / ".ci/markdown.txt"), cwd=work)
    run(str(python), "-m", "pip", "check", cwd=work)
    run(str(python), "-I", "-c", "import astree, parse_md", cwd=work)
    run(str(python), "-I", "-W", "error::ResourceWarning", "-m", "unittest", "discover", "-s", str(work / "tests"), "-q", cwd=work)
    subprocess.run([str(python), "-I", "-X", "utf8", str(ROOT / "examples/markdown_rendering.py")], cwd=work,
                   check=True, capture_output=True, encoding="utf-8")



def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dist", type=Path, default=ROOT / "dist")
    parser.add_argument("--ev", required=True, type=Path)
    parser.add_argument("--tag")
    parser.add_argument("--receipt", type=Path)
    args = parser.parse_args()
    if args.tag and args.tag != f"v{VERSION}":
        parser.error("Tag not matched to version")
    if args.dist.exists() and any(args.dist.iterdir()):
        parser.error("Output directory must be empty")
    run(str(args.ev), "build", "--backend", "declared", "--dist", str(args.dist), ".", cwd=ROOT)
    dist = args.dist.resolve()
    wheels = list(dist.glob("escape_colors-*.whl"))
    archives = list(dist.glob("escape_colors-*.tar.gz"))
    if len(wheels) != 1 or len(archives) != 1:
        parser.error("expected one wheel and one source archive")
    with tempfile.TemporaryDirectory(prefix="escape-colors-check-") as temporary:
        work = Path(temporary)
        with zipfile.ZipFile(wheels[0]) as wheel:
            metadata_name = next(n for n in wheel.namelist() if n.endswith(".dist-info/METADATA"))
            metadata = BytesParser().parsebytes(wheel.read(metadata_name))
            assert metadata["Name"] == "escape-colors" and metadata["Version"] == VERSION
            assert metadata["Requires-Python"] == ">=3.14" and metadata["Keywords"]
            assert metadata.get_payload(decode=True).decode("utf-8").strip() == (ROOT / "README-pypi.md").read_text().strip()
        verify_wheel(wheels[0], work / "wheel")
        with tarfile.open(archives[0]) as archive:
            archive.extractall(work / "source", filter="data")
        sources = list((work / "source").iterdir())
        if len(sources) != 1 or not (sources[0] / "pyproject.toml").is_file():
            raise ValueError("source archive does not contain one complete project")
        rebuilt = work / "rebuilt"
        run(str(args.ev), "build", "--backend", "declared", "--dist", str(rebuilt), str(sources[0]), cwd=work)
        rebuilt_wheels = list(rebuilt.glob("*.whl"))
        if len(rebuilt_wheels) != 1:
            raise ValueError("source build did not produce one wheel")
        assert rebuilt_wheels[0].read_bytes() == wheels[0].read_bytes(), "Rebuilt wheel differs"
        verify_wheel(rebuilt_wheels[0], work / "source-wheel")
    if args.receipt:
        source_sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True, cwd=ROOT).strip()
        args.receipt.write_text(json.dumps({
            "commit": source_sha, "version": VERSION,
            "sha256": {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in wheels + archives},
        }, indent=2) + "\n", encoding="utf-8")
    print("Verified wheel and source archive in clean installations.")


if __name__ == "__main__":
    main()
