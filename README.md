# zedk 简体中文版

为 [zedk](https://github.com/kohlschuetter/zedk) 提供原生简体中文界面的 UEFI Setup 与 Shell。中文点阵字体、显示列宽修正和动态 HII 汉化移植自 [UniversalAMDFormBrowser_zh-CN](https://github.com/moeskia/UniversalAMDFormBrowser_zh-CN)，并接入 zedk 的源码构建流程。

zedk 是受 UniversalAMDFormBrowser 启发的独立开源项目，并非原版 UMAF 源码。中文实现已合入 `main`，后续开发统一在本项目进行；原项目保留为历史实现与复现资料。

**实机状态：已在 ASUS M6501RMAS（BIOS 313）上通过实机测试。**

![设备管理器动态汉化](docs/previews/device-manager.png)

## 功能

- 启动后默认进入中文 Setup，包含设备管理器、启动管理器、启动维护管理器。
- 中文 UEFI Shell：内置命令帮助、错误提示、文本编辑器、十六进制编辑器及 PCI/SMBIOS/ACPI 等输出均已汉化。命令名、参数、GUID、变量名和技术标识保留原样。
- 动态 HII 汉化：安全启动、驱动健康管理器、iSCSI 及已收录的 OEM（CBS/PBS 等）字符串显示中文，未知厂商文本保留原文。
- 不改写 `PlatformLang` 或 `PlatformLangCodes`，语言项只显示一个“简体中文”。
- 默认启动不执行 AMI 隐藏设置解锁。

## 测试状态

| 环境 | 结果 |
| --- | --- |
| ASUS M6501RMAS 实机（BIOS 313） | 通过 |
| QEMU + OVMF | Setup、Shell、编辑器、F9/F10 确认框、会话往返等回归通过 |
| 原 BIOS CBS/PBS 只读回放 | 通过（M6501RMAS.313，仅回放表单，不代表完整 OEM BIOS 启动） |
| 自动测试 | 98 项：96 项通过，2 项因缺少私有 BIOS 和 Windows 符号链接权限跳过 |
| USB 串口控制台 | 沿用上游的**实验性**状态，未验证 |

其他型号尚未测试。Shell 译文经过结构检查和重点复核，专业说明仍可继续校订。详细环境、日志和限制见 [验证记录](docs/VALIDATION.md)。

## 实机使用

1. 从构建产物取得 `zedk.zip`，将**整个压缩包内容**解压到 FAT32 U 盘根目录。需保留 `EFI/BOOT/BOOTX64.EFI`、根目录下所有 EFI 和 `.nsh` 脚本，不要只复制启动文件。
2. 在固件启动菜单选择 U 盘的 UEFI 启动项。本项目没有受信任的 Secure Boot 签名，需要设备允许启动这些 EFI。
3. 默认进入中文 Setup。选择“UEFI Shell”进入命令行，输入 `exit` 返回 Setup；选择“继续”结束会话并将控制权交回固件。
4. 如果已经在其他 UEFI Shell 中，切换到 U 盘后执行 `ZedkLauncher.efi`。直接运行 `UiApp.efi` 不会建立完整的字体与汉化会话。

> [!WARNING]
> Setup 会修改真实固件设置。隐藏选项或不合适的设置可能导致无法开机。测试前请先掌握目标设备的 BIOS 恢复方法。

### 手动 AMI 解锁

仅在明确需要且目标固件支持时，手动执行 `unlock-ami.nsh`。脚本显示警告并等待按键后运行：

```text
setup_var.efi AmiSetupFormSetVar:0x00=1
```

该命令会写入 NVRAM 变量，影响不止界面显示。不同固件上该变量可能不存在，或持久化行为不同。正常启动、普通预览和 OEM 只读预览都不会自动执行此操作。

`prepare-setup.nsh` 仅保留上游手动准备浏览器的功能，不写入变量；通常直接使用 `ZedkLauncher.efi` 即可。

## 从源码构建

仅输出 X64 RELEASE。依赖版本固定：

| 组件 | 源码提交 / 版本 |
| --- | --- |
| 主 EDK II | `b7a715f7c03c45c6b4575bf88596bfd79658b8ce` |
| DisplayEngine（`edk2-stable202508`） | `d46aa46c8361194521391aa581593e556c707c6e` |
| setup_var.efi | `f36c98be3b2d8541bfb18800baaa734802fab888` |
| Rust 工具链 | `1.88.0` |

推荐在 Linux 中克隆源码。不要把 Windows 下 CRLF 换行的工作树直接用作 Linux EDK II 源码树。

```sh
git clone https://github.com/moeskia/zedk_zh-CN.git
cd zedk_zh-CN
./build.sh
```

`build.sh` 自动选用 container、Podman 或 Docker 运行 Alpine Linux 3.23，也可以用第一个参数指定容器程序。容器构建无需终端，可直接用于 CI。

已安装 GCC、make、Git、NASM、UUID 开发库、Python 3、zip 和 rustup 的 Linux 主机可以不用容器：

```sh
./scripts/suite.sh
```

构建流程：校验源码提交 → 应用资源与源码补丁 → 重新生成完整字库 → 运行回归测试 → 编译打包。补丁可重复执行（幂等）；源码基线不符、资源缺失或占位符损坏都会使构建失败。

产物：

- `target/suite/`：解压后的套件，其中 `SHA256SUMS.txt` 校验每个分发文件。
- `target/zedk.zip` 与 `target/zedk.zip.sha256`。
- GitHub Actions 构建结果在本仓库 Actions 页的 `zedk-zh-CN-x64` 附件中。

`scripts/clean.sh` 只清理本项目的构建输出，不会清理依赖、翻译数据或私有 BIOS。

<details>
<summary>可重复构建说明</summary>

- DisplayEngine 使用独立的固定输出目录，不受 Git `-dirty` 后缀影响。
- `prepared_worktree_dirty` 如实记录源码准备后已跟踪文件的状态。FTDI、UnloadUUID 等源码应用汉化后，该值可能为 `true`。它忽略子模块内部的工作树改动，但不忽略子模块提交变化。
- 源码、Rust 和 crate 版本以及 ZIP 文件顺序和时间戳均已固定；Alpine 镜像、系统软件包和 GCC 未锁定到精确二进制，因此不保证跨环境逐字节一致。

</details>

## QEMU 预览

Windows 上安装 QEMU 及配套的 `OVMF_CODE_4M.fd`、`OVMF_VARS_4M.fd` 后，在解压后的套件根目录运行：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Start-Zedk-Preview.ps1
```

或在源码目录运行：

```powershell
./tools/Start-Zedk-Preview.ps1 -QemuPath 'D:/msys64/ucrt64/bin/qemu-system-x86_64.exe'
```

需要时用 `-OvmfDirectory` 指定固件目录。脚本会先校验整个套件，再把 U 盘内容和 OVMF 变量文件复制到唯一的临时目录，以只读方式使用原版 OVMF CODE 启动，不会修改安装目录中的 OVMF。

临时目录中的 `session.json` 记录本次进程、QMP 端口和启动参数，日志也保存在这里。在预览中选择“继续”会完成清理并关闭虚拟机。正式分发包不含任何预览标记。

### 原 BIOS 的 CBS/PBS 只读回放

标准构建和公开分发不需要 BIOS。只有这个预览模式需要本机 Python 3。

在解压后的正式套件根目录运行：

```powershell
python -m pip install uefi_firmware==1.17
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Start-Zedk-Preview.ps1 -OemForms
```

在源码目录运行：

```powershell
python -m pip install -r requirements.txt
./tools/Start-Zedk-Preview.ps1 -OemForms -BiosPath '本机路径/M6501RMAS.313' -QemuPath 'QEMU程序路径'
```

目前只接受已校验的 ASUS M6501RMAS.313：

```text
SHA-256 e0e2c51da5b47b19809867339d331a341de84e5443b39870c4936ea0cab0454e
```

提取器在临时目录保存原始 Forms/Strings 包、模拟内存和元数据，交给预编译的 `OemFormsPreview.efi` 读取，无需安装 MinGW、GNU-EFI 或重新编译 EFI。退出 CBS 根页后进入 PBS，再次退出即结束预览。

此模式在 OVMF 中回放原始表单和说明，**并未启动完整 OEM BIOS**：

- 数值来自受约束的模拟内存，既不是实机读数，也不是厂商默认值。
- 配置提交会被拒绝，不执行 OEM 驱动或硬件回调，因此无法验证相关硬件功能。
- 私有 BIOS、提取包、模拟内存和预览标记都不会进入 Git 或正式 ZIP。

![原 BIOS CBS 表单回放](docs/previews/cbs-cpu.png)

## 汉化实现与维护

| 路径 | 内容 |
| --- | --- |
| `src/efi/Zedk/Localization/` | 基于官方 EDK II 类型的字体、控制台和动态 HII 会话库 |
| `src/efi/Zedk/ZedkLauncher/` | 建立和恢复会话，启动浏览器、UiApp 与 Shell |
| `i18n/native-setup.json`、`i18n/native-shell*.json` | 源码界面、帮助和直接输出的冻结译文，构建不依赖在线翻译 |
| `i18n/native-generic-hii.json` | 安全启动、驱动健康管理器、OVMF 平台和 iSCSI 的通用 HII 译文及安全启动动态状态；校验固定源码、原文和实际注册的包 GUID |
| `i18n/oem/*.csv` | OEM 精确字符串映射，以及仅对无歧义原文启用的全文回退 |
| `tools/localize_sources.py`、`tools/localize_setup.py`、`patches/` | 受源码哈希约束的原生资源和逻辑补丁 |
| `tools/generate_runtime.py` | 从最终译文生成字库、动态词典和自有中文包 GUID 清单 |
| `tests/` | 资源、占位符、字形、显示列宽测试及生产 C 错误路径探针 |

### 字体

采用 GNU Unifont 原生 8×16 / 16×16 点阵，适配 UEFI 的 19 像素字符单元，对字形记录、界面边框符号、双列字符和换行分别处理。字库由全部译文生成，**新增译文后必须重建字库**，不能只更新 CSV。

### 动态 HII 匹配

自有包提供真实的 `zh-CN` 资源并保留英文原文。运行时只对本会话注册的包和语言资源选择中文。动态文本依次按以下规则匹配，并兼容换行差异：

1. 已核准的包 GUID + 原文
2. 精确字符串 ID + 原文
3. 无歧义的全文回退

`Enabled` / `Disabled` 这类通用词不会影响未知设备包。未知厂商文本保留原文；专有的非 HII 图形界面不在覆盖范围内。

### 会话恢复

退出时恢复本会话对 HII、控制台和字体的改动，但保留会话期间被外部更新的字符串。恢复出错时保留第一个错误；如果仍有接口引用本程序，则保留代码并等待重试。浏览器驱动采用上游的协议替换模型，SetupBrowser 没有完整的卸载入口，驱动镜像可能保持驻留；恢复协议并不等于释放驱动的全部内部资源。

### 串口

串口控制台按 VT-UTF8 处理双列字符。USB 串口沿用上游的实验性状态，需要真实设备进一步验证。

## 许可与来源

- zedk 原有代码：Apache-2.0
- EDK II：BSD-2-Clause-Patent
- setup_var：MIT / Apache-2.0
- 汉化移植部分：沿用原项目的 MIT 许可
- GNU Unifont 字形及字体嵌入例外：见 `licenses/`
- FTDI 驱动：沿用其原始来源和许可声明

完整列表见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
