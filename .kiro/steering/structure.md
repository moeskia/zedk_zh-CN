---
inclusion: always
---

# 项目结构与架构

## 目录

| 路径 | 内容 |
| --- | --- |
| `src/efi/Zedk/ZedkLauncher/` | 入口（`EFI/BOOT/BOOTX64.EFI`）。安装 `ZEDK_SESSION_PROTOCOL`（`Include/Protocol/ZedkSession.h`），在 Setup 与 Shell 之间循环，直到用户选择“继续” |
| `src/efi/Zedk/Localization/` | `ZedkLocalizationLib`：字体注册、控制台列宽和 HII 会话 |
| `src/efi/Zedk/Localization/Generated/` | 生成文件（已提交）：`RuntimeStrings.h`、`OwnedGuids.h`、`FontData.c` |
| `src/efi/Zedk/OemFormsPreview/` | 在 OVMF 中用模拟内存回放 OEM IFR/字符串，拒绝所有写入 |
| `src/efi/Zedk/UnloadUUID/` | 上游工具，已汉化字符串 |
| `src/efi/Edk2PlatformDrivers/FtdiUsbSerialDxe/` | FTDI USB 串口驱动。`scripts/build.sh` 解析模块时优先使用 `src/efi/<pkg>` |
| `src/suite/` | 套件中的 EFI 脚本（`.nsh`） |
| `i18n/` | 冻结译文：`native-setup.json`、`native-shell*.json`、`native-generic-hii.json`、`oem/*.csv` |
| `patches/` | `shell-*.patch`、`terminal-*.patch`、`setup-*` 片段及 `setup-baselines.json` |
| `tools/` | 汉化、生成、打包和预览脚本 |
| `tests/` | Python 测试与 C 探针（`*_probe.c`） |
| `dependencies/` | 固定提交的子模块（edk2、setup_var.efi） |
| `target/`、`worktrees/` | 已 gitignore，构建输出与临时工具，不属于源码 |

## 固定源码 + 哈希约束的就地汉化

上游源码不 fork，固定提交后在构建时就地修改。子模块工作树被修改是预期行为，`source-versions.json` 的 `prepared_worktree_dirty` 记录这一点。

- `i18n/native-shell*.json` 包含 `uni`/`literals`/`docs` 译文以及 `sha256`（上游文件）、`localized_sha256`（期望结果）和 edk2 的 `patched_sha256`（打补丁后）。哈希不匹配的文件、输出哈希不等于 `localized_sha256` 的译文都会被 `localize_sources.py` 拒绝。**手改译文必须重新生成哈希**，否则构建失败。`tools/shell_catalog.py edk2|setup-var|zedk` 从固定上游源码重新生成目录。
- `patches/*.patch` 用 `git apply` 应用，已能反向应用时跳过。生成器：`tools/shell_make_patches.py`、`shell_width_patches.py`、`shell_acpi_patch.py`。
- `i18n/native-setup.json` 与 `patches/setup-*` 驱动 `localize_setup.py`，处理 UiApp、DisplayEngine、CustomizedDisplayLib，以及弹窗宽度和省略号修正。
- 每个应用步骤必须幂等，并同时支持 LF 和 CRLF 基线；测试会覆盖两种情况。

## 运行时生成（`tools/generate_runtime.py`）

- `RuntimeStrings.h`：由 `i18n/oem/*.csv` 和 `i18n/native-generic-hii.json` 经 `runtime_strings.py` 生成的动态 HII 词典，排除有歧义的 ID 和原文。
- `OwnedGuids.h`：扫描已汉化模块中的 `HiiAddPackages` 得到包 GUID，无法解析时构建失败。
- `FontData.c`：覆盖全部译文的 Unifont 8×16/16×16 字形子集，填充到 UEFI 19 像素字符单元。

**任何译文改动后都要重跑生成器并提交 `Generated/`**。字库只含译文中出现的字形，CI 会检查差异。

## HII 匹配与会话恢复

- 匹配顺序：已核准的包 GUID + 原文 → 精确 ID + 原文 → 无歧义全文回退。
- 退出时恢复本会话的 HII、控制台和字体改动，保留期间被外部更新的字符串。恢复保留第一个错误；仍有接口引用本镜像时代码驻留，以便重试。

## 打包（`tools/package.py`）

生成 `target/suite/`、`SHA256SUMS.txt`、`source-versions.json` 和确定性的 `target/zedk.zip`（`SOURCE_DATE_EPOCH` 取最后一次提交）。公开文件列表是显式白名单（`SUITE_FILES` 等），缺失或为符号链接的文件会使构建失败。新增分发文件时要同时更新白名单和相关测试。
