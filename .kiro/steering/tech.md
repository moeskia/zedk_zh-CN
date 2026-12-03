---
inclusion: always
---

# 技术栈与命令

- EDK II（C）：主树 `b7a715f7c03c45c6b4575bf88596bfd79658b8ce`；DisplayEngine 来自 `edk2-stable202508` `d46aa46c8361194521391aa581593e556c707c6e`（位于 `worktrees/edk2-stable202508` 的 git worktree）。
- setup_var.efi（Rust 1.88.0）：`f36c98be3b2d8541bfb18800baaa734802fab888`。
- 构建工具与测试：Python 3（unittest），C 探针用主机 `gcc` 针对 EDK II 头文件编译。
- Windows 预览：PowerShell + QEMU + OVMF。

## 构建

```sh
./build.sh                 # 容器构建（container/podman/docker，Alpine 3.23；第一个参数可指定容器程序）
./scripts/suite.sh         # 已配置好的 Linux 主机上直接运行同一流程
```

`suite.sh` 的顺序：`scripts/init.sh`（子模块、固定提交校验、worktree、BaseTools）→ `tools/localize_sources.py` → `tools/localize_setup.py`（两棵 EDK II 树）→ `tools/generate_runtime.py` → 单元测试 → EDK II 构建 → `scripts/build-setup_var.sh` → `tools/package.py`。

单独构建模块（需先完成 init 和汉化）：

```sh
./scripts/build.sh main
./scripts/build.sh main Zedk/ZedkLauncher Zedk/UnloadUUID Zedk/OemFormsPreview
./scripts/build.sh display MdeModulePkg/Universal/DisplayEngineDxe
```

`scripts/clean.sh` 只删除 `target/build`、`target/suite` 和 zip。

## 测试

```sh
python3 -m unittest discover -s tests
python3 -m unittest discover -s tests -p 'test_runtime_strings.py'
python3 -m unittest discover -s tests -p 'test_runtime_strings.py' -k test_ambiguous_keys_and_exact_sources
```

没有初始化 `dependencies/edk2` 或没有 `gcc` 时，很多测试会跳过。Windows 上部分测试回退到 `D:/msys64/mingw64/bin/gcc.exe`。OEM BIOS 测试需要私有文件 `inputs/bios/M6501RMAS.313`。

## CI 使用的幂等 / 漂移检查

```sh
python3 tools/localize_sources.py --zedk . --check
python3 tools/localize_sources.py --edk2 dependencies/edk2 --check
python3 tools/localize_sources.py --setup-var dependencies/setup_var.efi --check
python3 tools/localize_setup.py --edk2 dependencies/edk2 --check
python3 tools/localize_setup.py --edk2 worktrees/edk2-stable202508 --check
python3 tools/generate_runtime.py --edk2 dependencies/edk2 --edk2 worktrees/edk2-stable202508
git diff --exit-code -- src/efi/Zedk/Localization
```

## QEMU 预览（Windows）

```powershell
./tools/Start-Zedk-Preview.ps1 -QemuPath 'D:/msys64/ucrt64/bin/qemu-system-x86_64.exe'
./tools/Start-Zedk-Preview.ps1 -OemForms -BiosPath '<M6501RMAS.313>' -QemuPath '<qemu>'   # 需 pip install -r requirements.txt
```

## 环境注意

- 换行遵循 `.gitattributes`：`.sh/.py/.c/.h/.json/.patch` 为 LF，`.ps1/.cmd` 为 CRLF，`.csv` 及部分 `src/suite` 文本按二进制处理。
- 不要把 Windows CRLF 检出直接用作 Linux EDK II 构建树。
- 当前工作环境是 Windows PowerShell；Linux 构建通过 WSL 或容器进行。
