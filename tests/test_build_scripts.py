import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GIT = shutil.which("git")
BASH = (shutil.which("bash", path=str(Path(GIT).parent)) if GIT else None) or shutil.which("bash")


@unittest.skipUnless(BASH and GIT, "Bash and Git are required")
class BuildScriptTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(prefix="zedk-build-")
        self.addCleanup(self.directory.cleanup)
        self.root = Path(self.directory.name) / "old checkout"
        (self.root / "scripts").mkdir(parents=True)
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.log = Path(self.directory.name) / "calls.txt"

    def executable(self, name, content):
        path = self.bin / name
        path.write_text("#!/bin/bash\nset -eu\n" + content, encoding="utf-8", newline="\n")
        path.chmod(0o755)
        return path

    def run_script(self, name, *arguments, extra_env=None):
        environment = dict(os.environ, TEST_BIN=self.bin.as_posix(), TEST_LOG=self.log.as_posix())
        environment.update(extra_env or {})
        command = 'export PATH="$(cd "$TEST_BIN" && pwd):/usr/bin:/bin"; exec bash "$@"'
        result = subprocess.run([BASH, "-c", command, "bash", (self.root / "scripts" / name).as_posix(), *arguments],
                                cwd=self.root, env=environment, text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result

    def test_setup_var_bootstraps_alpine_rustup_init(self):
        shutil.copyfile(ROOT / "scripts/build-setup_var.sh", self.root / "scripts/build-setup_var.sh")
        (self.root / "dependencies/setup_var.efi").mkdir(parents=True)
        self.executable("git", "printf '%s\\n' f36c98be3b2d8541bfb18800baaa734802fab888\n")
        self.executable("python3", "printf 'localize %s\\n' \"$*\" >> \"$TEST_LOG\"\n")
        self.executable("rustup-init", '''
printf 'rustup-init %s\n' "$*" >> "$TEST_LOG"
mkdir -p "$CARGO_HOME/bin"
cp "$TEST_BIN/mock-rustup" "$CARGO_HOME/bin/rustup"
cp "$TEST_BIN/mock-cargo" "$CARGO_HOME/bin/cargo"
printf 'export PATH="%s:$PATH"\n' "$(cd "$CARGO_HOME/bin" && pwd)" > "$CARGO_HOME/env"
''')
        self.executable("mock-rustup", '''
printf 'rustup %s\n' "$*" >> "$TEST_LOG"
case "$1" in
  run) exit 1 ;;
  target) [[ $2 != list ]] || exit 0 ;;
esac
''')
        self.executable("mock-cargo", "printf 'cargo %s\\n' \"$*\" >> \"$TEST_LOG\"\n")
        self.run_script("build-setup_var.sh", extra_env={"CARGO_HOME": (self.root / "cargo home").as_posix()})
        calls = self.log.read_text().splitlines()
        self.assertIn("rustup-init --no-modify-path -y --profile minimal --default-toolchain none", calls)
        self.assertIn("rustup toolchain install 1.88.0 --profile minimal --target x86_64-unknown-uefi", calls)
        self.assertIn("rustup target add x86_64-unknown-uefi --toolchain 1.88.0", calls)
        self.assertEqual(calls[-1], "cargo +1.88.0 build --locked --release --target x86_64-unknown-uefi")

    def test_container_keeps_checkout_absolute_path_and_arguments(self):
        shutil.copyfile(ROOT / "scripts/build-container.sh", self.root / "scripts/build-container.sh")
        container = self.executable("container", "printf '%s\\n' \"$@\" > \"$TEST_LOG\"\n")
        self.run_script("build-container.sh", container.as_posix(), "two words")
        calls = self.log.read_text().splitlines()
        mount = calls[calls.index("--volume") + 1]
        source, destination = mount.split(":")
        self.assertEqual(source, destination)
        self.assertEqual(calls[-2:], [destination + "/scripts/build-alpine.sh", "two words"])

    def git(self, path, *arguments):
        result = subprocess.run([GIT, "-C", str(path), *arguments], text=True, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        return result.stdout.strip()

    def prepare_init(self):
        commits = []
        for name in ("edk2", "setup_var.efi"):
            dependency = self.root / "dependencies" / name
            dependency.mkdir(parents=True)
            self.git(dependency, "init")
            self.git(dependency, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "--allow-empty", "-m", "fixture")
            commits.append(self.git(dependency, "rev-parse", "HEAD"))
        script = (ROOT / "scripts/init.sh").read_text()
        for original, replacement in zip(("b7a715f7c03c45c6b4575bf88596bfd79658b8ce",
                                          "f36c98be3b2d8541bfb18800baaa734802fab888",
                                          "d46aa46c8361194521391aa581593e556c707c6e"),
                                         (commits[0], commits[1], commits[0])):
            script = script.replace(original, replacement)
        (self.root / "scripts/init.sh").write_text(script, newline="\n")
        self.executable("git", f'''
if [[ $1 == submodule || ( $1 == -C && $3 == submodule ) ]]; then exit 0; fi
exec '{Path(GIT).as_posix()}' "$@"
''')
        self.executable("make", "exit 0\n")

    def test_init_repairs_relocated_worktree(self):
        self.prepare_init()
        self.run_script("init.sh")
        worktree = self.root / "worktrees/edk2-stable202508"
        (worktree / "local-change.txt").write_text("preserve me")
        moved = self.root.with_name("new checkout")
        self.root.rename(moved)
        self.root = moved
        self.bin = moved / "bin"
        self.run_script("init.sh")
        worktree = self.root / "worktrees/edk2-stable202508"
        self.assertEqual(self.git(worktree, "rev-parse", "HEAD"),
                         self.git(self.root / "dependencies/edk2", "rev-parse", "HEAD"))
        self.assertEqual((worktree / "local-change.txt").read_text(), "preserve me")

    def test_init_prunes_deleted_worktree_registration(self):
        self.prepare_init()
        self.run_script("init.sh")
        worktree = self.root / "worktrees/edk2-stable202508"
        shutil.rmtree(worktree)
        self.run_script("init.sh")
        self.assertTrue((worktree / ".git").is_file())
        self.git(worktree, "rev-parse", "HEAD")

    def test_init_repairs_foreign_host_absolute_paths(self):
        self.prepare_init()
        self.run_script("init.sh")
        worktree = self.root / "worktrees/edk2-stable202508"
        metadata = Path((worktree / ".git").read_text().strip().removeprefix("gitdir: "))
        (worktree / ".git").unlink()
        (worktree / ".git").write_text("gitdir: /zedk/.git/modules/edk2/worktrees/edk2-stable202508\n")
        (metadata / "gitdir").write_text("/zedk/worktrees/edk2-stable202508/.git\n")
        self.run_script("init.sh")
        self.git(worktree, "rev-parse", "HEAD")


class PreviewPathTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("pwsh"), "PowerShell is required")
    def test_root_and_directory_manifest_boundaries(self):
        script = (ROOT / "tools/Start-Zedk-Preview.ps1").read_text(encoding="utf-8")
        prefix = next(line for line in script.splitlines() if line.strip().startswith("$sourcePrefix ="))
        code = "$ErrorActionPreference = 'Stop'\n"
        for source in (ROOT.anchor, str(Path(ROOT.anchor) / "suite")):
            # Normalize like Resolve-Path; MSYS2 Python yields forward slashes on Windows.
            code += f"$source = [IO.Path]::GetFullPath('{source}')\n{prefix}\n"
            code += '''
$child = [IO.Path]::GetFullPath((Join-Path $source 'Shell.efi'))
if (-not $child.StartsWith($sourcePrefix, [StringComparison]::OrdinalIgnoreCase)) { throw 'child rejected' }
'''
        code += '''
$sibling = [IO.Path]::GetFullPath((Join-Path $source '../suite-other/Shell.efi'))
if ($sibling.StartsWith($sourcePrefix, [StringComparison]::OrdinalIgnoreCase)) { throw 'sibling accepted' }
'''
        result = subprocess.run([shutil.which("pwsh"), "-NoProfile", "-NonInteractive", "-Command", code],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
