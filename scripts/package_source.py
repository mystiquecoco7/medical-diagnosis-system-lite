"""Build a small source update archive for an existing MMADS installation."""
from pathlib import Path
import subprocess
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIRS = {"backend", "config", "frontend", "modules", "scripts", "utils"}
SOURCE_EXTENSIONS = {".py", ".vue", ".js", ".ts", ".css", ".html", ".json", ".md",
                     ".txt", ".bat", ".cmd", ".ps1", ".yaml", ".yml", ".lock"}
LOCAL_DIRS = {"node_modules", "dist", "data", "logs", "__pycache__"}
EXCLUDED = {"config/email_config.json"}


def source_paths():
    # Git finds both tracked sources and new files while respecting .gitignore.
    output = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT
    )
    for name in sorted(set(output.decode("utf-8").split("\0")) - {""}):
        path = Path(name)
        if len(path.parts) > 1 and path.parts[0] not in SOURCE_DIRS:
            continue
        if set(path.parts) & LOCAL_DIRS or name in EXCLUDED:
            continue
        if name not in {".gitignore", ".env.example"} and path.suffix.lower() not in SOURCE_EXTENSIONS:
            continue
        if any(part.startswith(".") for part in path.parts) and name not in {".gitignore", ".env.example"}:
            continue
        if (ROOT / path).is_file():
            yield path


def main():
    output = ROOT / ".local-run" / "packages" / "MMADS-source-update.zip"
    output.parent.mkdir(parents=True, exist_ok=True)
    paths = list(source_paths())
    with ZipFile(output, "w", compression=ZIP_DEFLATED, compresslevel=9) as archive:
        for path in paths:
            archive.write(ROOT / path, path.as_posix())
        archive.writestr(
            "SOURCE_UPDATE_README.txt",
            "MMADS source update for an existing project.\n"
            "Stop the running backend and frontend, then extract into the project root, replacing source files.\n"
            "Keep the existing models, images, fonts, dependencies, runtime data, .env and email configuration.\n"
            "This archive excludes model weights, binary assets, notebooks, local configuration and databases.\n"
            "Run the root BAT to start services; install updated dependencies separately if needed.\n",
        )
    with ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("Archive integrity check failed")
    print(f"{output}\n{len(paths)} source files, {output.stat().st_size / 1024:.1f} KiB")


if __name__ == "__main__":
    main()
