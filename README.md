# zedk 简体中文版

本项目将 [UniversalAMDFormBrowser_zh-CN](https://github.com/moeskia/UniversalAMDFormBrowser_zh-CN) 的中文点阵字体、显示列宽修正和动态 HII 汉化移植到 [zedk](https://github.com/kohlschuetter/zedk) 的源码构建流程。zedk 是受 UniversalAMDFormBrowser 启发的独立开源项目，并非原版 UMAF 源码。

中文实现已合入 `main`，后续开发统一在本项目进行。原项目保留为历史实现与复现资料。

启动后默认进入中文 Setup，提供设备管理器、启动管理器、启动维护管理器及中文 UEFI Shell。Shell 的内置命令帮助、错误提示、文本编辑器、十六进制编辑器及 PCI/SMBIOS/ACPI 等输出均纳入源码翻译清单。命令名、参数、GUID、变量名和技术标识保留原样。

汉化会话不改写 `PlatformLang` 或 `PlatformLangCodes`；语言项只显示一个“简体中文”。默认启动不执行 AMI 隐藏设置解锁。

## 实机使用

1. 从本项目构建产物中取得 `zedk.zip`，解压**整个压缩包内容**到 FAT32 U 盘根目录。应保留 `EFI/BOOT/BOOTX64.EFI`、根目录所有 EFI 和 `.nsh` 脚本。不要只复制启动文件。
2. 使用固件启动菜单选择 U 盘的 UEFI 启动项。本项目未提供受信任的 Secure Boot 签名，需要设备允许启动这些 EFI。
3. 默认进入中文 Setup；选择“UEFI Shell”进入命令行，输入 `exit` 返回 Setup。“继续”结束本次会话并将控制权交回固件。
4. 已在其他 UEFI Shell 中时，可先切换到 U 盘，再执行 `ZedkLauncher.efi`。直接运行 `UiApp.efi` 不会建立完整的字体与汉化会话。

Setup 可以修改真实固件设置。隐藏选项及不合适的设置可能造成无法启动，测试前应掌握目标设备的设置恢复方法。QEMU 预览不等同于实机兼容性验证。

### 手动 AMI 解锁

只有明确需要且目标固件支持时，才手动执行 `unlock-ami.nsh`。脚本显示警告并等待按键后运行：

```text
setup_var.efi AmiSetupFormSetVar:0x00=1
```

这会写入 NVRAM 变量，并非只改变界面语言。不同固件上该变量可能不存在，或具有不同的持久化行为。正常启动、普通预览和 OEM 只读预览都不会自动执行此操作。

`prepare-setup.nsh` 仅保留上游手动准备浏览器的功能，不包含变量写入；通常直接使用 `ZedkLauncher.efi`。

## 从源码构建

仅输出 X64 RELEASE。依赖固定为：

| 组件 | 源码提交 |
| --- | --- |
| 主 EDK II | `b7a715f7c03c45c6b4575bf88596bfd79658b8ce` |
| DisplayEngine，`edk2-stable202508` | `d46aa46c8361194521391aa581593e556c707c6e` |
| setup_var.efi | `f36c98be3b2d8541bfb18800baaa734802fab888` |
| Rust 工具链 | `1.88.0` |

推荐在 Linux 克隆源码。不要将 Windows 的 CRLF 工作树直接作为 Linux EDK II 源码树使用。

```sh
git clone https://github.com/moeskia/zedk_zh-CN.git
cd zedk_zh-CN
./build.sh
```

`build.sh` 使用可用的 container、Podman 或 Docker，运行 Alpine Linux 3.23。容器构建支持无交互的 CI，不要求终端。也可以用第一个参数明确指定容器程序。

已配置 GCC、make、Git、NASM、UUID 开发库、Python 3、zip 和 rustup 的 Linux 主机可直接运行：

```sh
./scripts/suite.sh
```

构建依次检验源码提交，应用资源与源码补丁，重新生成完整字库，运行回归测试，然后编译和打包。补丁重复执行须保持幂等；源码基线不符、资源缺失或占位符损坏均导致失败。DisplayEngine 使用独立的固定输出目录，不受 Git `-dirty` 后缀影响。

产物为 `target/suite/`、`target/zedk.zip` 与 `target/zedk.zip.sha256`。套件中的 `SHA256SUMS.txt` 校验每个分发文件。GitHub Actions 构建结果位于本仓库 Actions 页的 `zedk-zh-CN-x64` 附件。

`prepared_worktree_dirty` 如实记录源码准备后的已跟踪文件状态；FTDI、UnloadUUID 等源码应用汉化后，该值可以为 `true`。它忽略子模块内部工作树改动，但不忽略子模块提交变化。固定源码、Rust 和 crate 版本及 ZIP 文件顺序、时间戳有助于重复构建；Alpine 镜像、系统软件包和 GCC 未锁定到精确二进制，因此不承诺跨环境逐字节一致。

`scripts/clean.sh` 只清理本项目的构建输出，不递归清理依赖、翻译数据或私有 BIOS。

## QEMU 预览

Windows 安装 QEMU 和配套的 `OVMF_CODE_4M.fd`、`OVMF_VARS_4M.fd` 后，在解压后的套件根目录运行：

```powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Start-Zedk-Preview.ps1
```

也可以在源码目录执行：

```powershell
./tools/Start-Zedk-Preview.ps1 -QemuPath 'D:/msys64/ucrt64/bin/qemu-system-x86_64.exe'
```

需要时以 `-OvmfDirectory` 指定固件目录。脚本校验整个套件，在唯一临时目录复制 U 盘内容与 OVMF 变量文件，使用只读原版 OVMF CODE 启动。不会修改安装目录的 OVMF，也不会修改 EFI 指令或复用旧 UMAF 模块。

临时目录中的 `session.json` 记录本次进程、QMP 端口及启动参数；同时保存日志。预览里的“继续”完成清理后关闭虚拟机。正式分发包不含任何预览标记。

### 原 BIOS 的 CBS/PBS 只读回放

标准构建与公开分发不需要 BIOS。只有此预览模式需要本机 Python 3。解压正式 ZIP 后，在其根目录安装提取依赖，再运行预览脚本选择原版 BIOS：

```powershell
python -m pip install uefi_firmware==1.17
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\Start-Zedk-Preview.ps1 -OemForms
```

从源码目录运行时使用：

```powershell
python -m pip install -r requirements.txt
./tools/Start-Zedk-Preview.ps1 -OemForms -BiosPath '本机路径/M6501RMAS.313' -QemuPath 'QEMU程序路径'
```

当前仅接受已校验的 ASUS M6501RMAS.313：

```text
SHA-256 e0e2c51da5b47b19809867339d331a341de84e5443b39870c4936ea0cab0454e
```

提取器在临时目录保存原始 Forms/Strings 包、模拟内存和元数据，再交给源码预编译的 `OemFormsPreview.efi` 读取。预览时无需安装 MinGW、GNU-EFI 或再次编译 EFI。CBS 根页退出后进入 PBS，随后退出即结束预览。

此方法在 OVMF 中回放原始表单和说明，**没有启动完整 OEM BIOS**。数值来自受约束的模拟内存，不是实机读数，也不能视为厂商默认值。配置提交被拒绝，不执行 OEM 驱动或硬件回调；无法验证相关硬件功能。私有 BIOS、提取包、模拟内存及预览标记不进入 Git 或正式 ZIP。

## 汉化实现与维护

- `src/efi/Zedk/Localization/`：使用官方 EDK II 类型的字体、控制台和动态 HII 会话库。
- `src/efi/Zedk/ZedkLauncher/`：统一建立和恢复会话，启动浏览器、UiApp 与 Shell。
- `i18n/native-setup.json`、`i18n/native-shell*.json`：源码界面、帮助和直接输出的冻结译文；构建不依赖在线翻译服务。
- `i18n/native-generic-hii.json`：安全启动、驱动健康管理器、OVMF 平台和 iSCSI 的通用 HII 资源，以及安全启动动态状态；校验固定源码、原始文本和实际注册包 GUID。
- `i18n/oem/*.csv`：OEM 精确字符串映射，以及仅对无歧义原文启用的全文回退。
- `tools/localize_sources.py`、`tools/localize_setup.py`、`patches/`：受源码哈希约束的原生资源和逻辑补丁。
- `tools/generate_runtime.py`：从最终译文生成字库、动态词典和自有中文包 GUID 清单。
- `tests/`：资源、占位符、字形、显示列宽及生产 C 错误路径探针。

字体采用 GNU Unifont 原生 8×16 / 16×16 点阵，适配 UEFI 的 19 像素字符单元。字形记录、界面边框符号、双列字符和换行分别处理。字库根据全部译文生成，不能在增加新译文后仅更新 CSV 而不重建字库。

自有包提供真实 `zh-CN` 资源并保留英文原文。运行时按本会话注册的包及语言资源选择中文；动态 HII 文本依次使用已核准的包 GUID/原文、精确 ID/原文及无歧义全文回退，并兼容换行差异。包内有确定含义的动态状态不会仅凭 `Enabled` / `Disabled` 等通用词影响未知设备包。未知的厂商文本保留原文，专有非 HII 图形界面不在此机制的覆盖范围内。

退出时恢复本会话的 HII 改动、控制台和字体；保留期间由外部更新的字符串。恢复错误保留首个错误，并在仍有接口引用本程序时保留代码、等待重试。浏览器驱动采用上游的协议替换模型；SetupBrowser 没有完整卸载入口，驱动镜像可能保持驻留。协议恢复不等同于卸载驱动全部内部资源。

串口控制台采用 VT-UTF8 的双列字符处理。USB 串口沿用上游的**实验性**状态，需要真实设备进一步验证。

## 验证与预览图

已完成固定源码 RELEASE 构建；完整测试运行 98 项，96 项通过，2 项因缺少私有 BIOS和Windows符号链接权限而跳过。本轮 QEMU 回归覆盖控制台混排宽度、行尾换行、底部滚屏、帮助文字完整输出、Shell 输入残留、编辑器单键确认和最终 ZIP 预览。此前 CBS/PBS 只读回放记录保留；本轮未重跑私有 BIOS 回放。

本次源码移植产物仍待实机测试。回放不代表完整 OEM BIOS 启动，也不验证真实变量值或硬件回调。Shell 译文经过结构检查和重点复核，专业说明仍可继续校订。详细环境、日志结果和限制见 [验证记录](docs/VALIDATION.md)。

![设备管理器动态汉化](docs/previews/device-manager.png)
![原 BIOS CBS 表单回放](docs/previews/cbs-cpu.png)

## 许可与来源

zedk 原有代码使用 Apache-2.0；EDK II 使用 BSD-2-Clause-Patent；setup_var 使用 MIT / Apache-2.0。汉化移植部分保留原项目的 MIT 许可。GNU Unifont 字形及字体嵌入例外见 `licenses/`。FTDI 驱动沿用其原始来源和许可声明。完整列表见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
