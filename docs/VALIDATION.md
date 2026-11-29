# 验证记录

日期：2026-11-29。以下记录区分源码测试、QEMU 界面验证与尚未完成的实机验证。

## 构建与自动测试

- Ubuntu 24.04 / WSL 原生 Linux 工作树完成固定 EDK II 源码的 X64 RELEASE 构建：Launcher、UiApp、SetupBrowser、独立 DisplayEngine、Shell、Terminal、PCI/FTDI 串口驱动、UnloadUUID 和 OEM 回放器。
- setup_var 使用 Rust 1.88.0、固定源码提交和 `Cargo.lock` 完成 RELEASE 构建。
- `python3 -m unittest discover -s tests`：68 项，成功，跳过 1 项私有 BIOS 测试；随后用本机原版 BIOS 单独运行该测试并通过。公开 CI 不提供私有 BIOS，保留这一跳过是预期行为。
- 测试包含官方 EDK II 头文件下编译运行的生产 C 探针：字体记录、控制台列宽、HII buffer 边界、包作用域、缓存更新、恢复错误及原浏览器 handle 生命周期。
- Shell 探针检查中文输入的插入、覆盖、移动、删除、补全、历史召回与跨行定位，以及 ACPI UTF-8 解码。资源测试使用 EDK II UNI 解析器逐项验证中文内容，并保护格式占位符、命令语法、MAN 解析键和 SFO 数据格式。
- 三类源码汉化分别在全 LF 与全 CRLF 基线上检查首次应用、重复应用、`--check` 及源码漂移拒绝。

运行自动测试需要已初始化的依赖源码；C 探针还需要 GCC。完整的固定源码准备、测试、编译和打包入口为 `./scripts/suite.sh`。

## QEMU 验证

环境：Windows QEMU 11.1.3，Q35，1 GiB 内存，配套原版 OVMF 4M。使用套件中的预览脚本，OVMF CODE 只读、VARS 复制到唯一临时目录。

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

- 尚未用本次源码移植产物完成真实主板启动测试；旧 raw 实现的实机照片不能作为本次产物的验证。
- OEM 模式只回放原始 IFR / Strings，数值为模拟值；没有启动完整 OEM BIOS，也不运行 OEM 硬件回调。已浏览的代表页面不等于逐页执行全部表单。
- 未知 OEM 字符串保留原文，无法由这份固定词典保证所有型号和未来固件完全中文。
- Shell 翻译采用机器辅助并冻结资源，经过结构检查及重点术语和界面复核；并非每条专业说明均经人工逐句审校。
- USB 串口仍为上游实验功能，未在本次测试中验证真实串口设备。
- 固定源码与工具链版本不构成跨 GCC、系统软件包或容器镜像的逐字节一致保证。
