# 验证记录

首轮记录：2026-11-29；本轮修复回归另列。以下区分源码测试、QEMU 界面验证与实机验证。

## 构建与自动测试

- Ubuntu 24.04 / WSL 原生 Linux 工作树完成固定 EDK II 源码的 X64 RELEASE 构建：Launcher、UiApp、SetupBrowser、独立 DisplayEngine、Shell、Terminal、PCI/FTDI 串口驱动、UnloadUUID 和 OEM 回放器。
- setup_var 使用 Rust 1.88.0、固定源码提交和 `Cargo.lock` 完成 RELEASE 构建。
- 最终 Miniforge Python、MSYS UCRT Python、独立 WSL Python 各运行 96 项测试，均为 94 项通过、2 项跳过。Windows 跳过私有 BIOS 和无权限创建真实符号链接的用例；WSL 跳过私有 BIOS 和未安装 PowerShell 的用例。符号链接保护另有模拟测试，WSL 的真实符号链接用例通过。
- 两套 BaseTools 自测分别通过 304、303 项；完整 `scripts/suite.sh` 退出码为 0。
- 测试包含官方 EDK II 头文件下编译运行的生产 C 探针：字体记录、控制台列宽、HII buffer 边界、包作用域、缓存更新、恢复错误及原浏览器 handle 生命周期。
- Shell 探针检查中文输入的插入、覆盖、移动、删除、补全、历史召回与跨行定位，以及 ACPI UTF-8 解码。资源测试使用 EDK II UNI 解析器逐项验证中文内容，并保护格式占位符、命令语法、MAN 解析键和 SFO 数据格式。
- 三类源码汉化分别在全 LF 与全 CRLF 基线上检查首次应用、重复应用、`--check` 及源码漂移拒绝。

运行自动测试需要已初始化的依赖源码；C 探针还需要 GCC。完整的固定源码准备、测试、编译和打包入口为 `./scripts/suite.sh`。

## QEMU 验证

环境：Windows QEMU 11.1.3，Q35，1 GiB 内存，配套原版 OVMF 4M。使用套件中的预览脚本，OVMF CODE 只读、VARS 复制到唯一临时目录。

以下常规界面和 OEM 回放保留首轮记录；本轮修复后的专项回归单列在后文。

| 项目 | 观察结果 |
| --- | --- |
| 中文 Setup、语言项 | 正常，语言项仅一个“简体中文” |
| 设备管理器 | 六个 OVMF 入口及选中项帮助显示中文 |
| 安全启动动态状态 | `Disabled` 显示为“已禁用” |
| 启动管理器、启动维护管理器 | 中文界面正常进入、返回 |
| Shell | 中文启动信息、`help ver`、无效参数错误、文本和十六进制编辑器帮助正常显示 |
| ACPI | `acpiview -s FACP` 中文字段正常显示，结束统计为 0 错误、0 警告 |
| 会话往返 | Shell 的 `exit` 返回中文 Setup，“继续”清理后关闭预览虚拟机；重复验证通过 |
| Windows 脚本 | PowerShell 5.1 标准预览、PowerShell 7 OEM 预览实际启动通过；临时路径含空格 |

截图为原始 QEMU 帧缓冲导出，未以示意图替代。

![中文 Setup](previews/setup.png)
![设备管理器](previews/device-manager.png)
![Shell 中文帮助](previews/shell-help.png)

### 本轮修复回归

使用独立 Linux 完整构建并校验过的套件。启动前及全部会话结束后，原套件 44 条 SHA-256 清单均匹配。通过 QMP 发送真实按键并导出原始帧缓冲；确认单键行为的步骤没有补发 Enter。

| 项目 | 实际结果 |
| --- | --- |
| F9 / F10 | 安全启动表单显示两个页脚；分别按键弹出“加载默认配置？”和“保存配置更改？”确认框，N 取消成功 |
| ESC 清空 | 输入 `dir f`、ESC、`ls` 后正常列目录，随后 `%lasterror%` 为 `0x0` |
| 历史缩短 | 长输入召回 `echo H` 后追加 `!`，严格输出 `H!` |
| Tab 缩短 | 从 `qa-zzzzzzzzzzzz.txt` 循环回 `qa-a.txt` 后追加 `!`，严格输出 `qa-a.txt!` |
| 零宽标记文件 | 分别打开含 4096 个 U+FFF0 / U+FFF1、随后接 `END_MARKER` 的 UTF-16LE 文件；两文件的可见后缀、移动及退出正常；另在 U+FFF0 文件打开帮助，随后 `ver` 正常；关机后文件码元未变 |
| 文本编辑器确认 | 修改后单按 C 返回编辑器、单按 N 放弃退出、单按 Y 保存退出；关机后读回文件确认保存结果 |
| 查找 / 替换 | “是否继续查找”单按 Y 移到下一处；“是否替换”单按 Y 立即将第三行 `needle` 改为 `REPL`，N 结束；本次替换放弃后未写入文件 |
| 十六进制编辑器 | 保存确认中单按 N 放弃、单按 Y 保存并退出；关机后读回字节确认结果 |
| 编辑器帮助遮罩 | 文本和十六进制帮助的原有 60 / 74 列填充范围没有底层残字，Ctrl-W 恢复文件画面；范围之外仍按上游设计保留文件内容 |
| 协议 / SFO / 列距 | `dh -p Smbios` 找到句柄；读回 `memmap -sfo` 文件全部为 ASCII；检查 `drivers -b`、`memmap -b`、`pci` 的列距 |
| 根目录预览脚本 | 用 SUBST 将完整套件映射到 `Q:\`，通过 Windows PowerShell 5.1 从根目录脚本实际启动成功 |
| 会话往返 / 清理 | 两轮正常预览完成 Shell 与中文 Setup 往返后选择“继续”，QEMU 均自行退出，退出码均为 0 |
| 失败提示 | 仅在第三轮临时 FAT 内将 `UiApp.efi` 改名；返回原版固件 Shell 后再次启动 Launcher，清楚显示 `Zedk failed: Not Found`，随后以 `reset -s` 关闭 |

![F9 默认配置确认](previews/qemu-f9.png)
![F10 保存确认](previews/qemu-f10.png)

其他本轮原始截图：[补全缩短执行结果](previews/qemu-shell-input.png)、[4096 个宽度标记文件](previews/qemu-edit-markers.png)、[编辑器确认按键](previews/qemu-edit-confirm.png)、[十六进制帮助遮罩](previews/qemu-hex-help.png)、[恢复字体后的报错](previews/qemu-error.png)。

安装目录中 OVMF CODE / VARS 的 SHA-256 前后不变，三个测试进程均已结束，临时 Q: 映射已移除。完整按键记录、59 张帧缓冲截图、三个会话描述和串口日志保留在本机临时诊断目录。

边界：上述标记文件是 QEMU 动态回归，不能替代生产 C 哨兵探针的堆边界检查。ReadString 的已有值含宽度标记由 C 探针覆盖，未记为键盘可达用例。本轮缺少私有 BIOS，未重跑下节 OEM 回放。串口仍有首轮日志中已存在的 `ASSERT [UiApp] PcdLib.c(158)`：来自 `BasePcdLibNull` 的 `PcdTestKeyUsed` 布尔查询，非本轮新增；它没有阻止界面、交互或正常关机，但本记录不宣称启动日志无断言。

## 原 BIOS 的只读表单回放

输入为原版 ASUS M6501RMAS.313，SHA-256：

```text
e0e2c51da5b47b19809867339d331a341de84e5443b39870c4936ea0cab0454e
```

实际浏览 CBS 根页、CPU 子页、选项弹窗和说明，以及 PBS 根页和 PCI Express 子页。CBS/PBS 注册和 `SendForm` 均返回成功。在 CBS 修改模拟值后选择保存，回放器拒绝提交；选择放弃后继续 PBS。日志关键项如下：

```text
ORIGINAL_IFR_SIMULATED_MEMORY_READ_ONLY=0000000000000001
REGISTER_CBS=0000000000000000
REGISTER_PBS=0000000000000000
SEND_FORM_CBS_STATUS=0000000000000000
REJECTED_WRITES=0000000000000001
SEND_FORM_PBS_STATUS=0000000000000000
FINAL_STATUS=0000000000000000
```

测试前后原 BIOS、安装目录中的 OVMF CODE / VARS 哈希未变化。提取包、模拟值和完整诊断日志保留在本机临时目录，不进入仓库或分发包。

![CBS CPU 子页](previews/cbs-cpu.png)
![PBS PCI Express 子页](previews/pbs-pcie.png)

## 验证边界

- 本次源码移植产物已在 ASUS M6501RMAS（BIOS 313）上通过实机测试；其他型号尚未实机验证。旧 raw 实现的实机照片不能作为本次产物的验证。
- OEM 模式只回放原始 IFR / Strings，数值为模拟值；没有启动完整 OEM BIOS，也不运行 OEM 硬件回调。已浏览的代表页面不等于逐页执行全部表单。
- 未知 OEM 字符串保留原文，无法由这份固定词典保证所有型号和未来固件完全中文。
- Shell 翻译采用机器辅助并冻结资源，经过结构检查及重点术语和界面复核；并非每条专业说明均经人工逐句审校。
- USB 串口仍为上游实验功能，未在本次测试中验证真实串口设备。
- 固定源码与工具链版本不构成跨 GCC、系统软件包或容器镜像的逐字节一致保证。
