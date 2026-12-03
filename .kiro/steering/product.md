---
inclusion: always
---

# 产品

zedk 的简体中文移植版：由固定版本 EDK II 源码构建的 UEFI U 盘套件，包含 Setup 浏览器、UiApp、UEFI Shell 和 setup_var.efi。移植内容为 Unifont 点阵字体、双列字符的列宽修正，以及动态 HII 字符串汉化。只输出 X64 RELEASE。

- 实机验证：ASUS M6501RMAS（BIOS 313）通过。其他型号未测试。
- 面向用户的文档（README.md、docs/VALIDATION.md）使用简体中文。

## 不可违反的约束

- 不写入 `PlatformLang` / `PlatformLangCodes`。语言列表只显示一个“简体中文”。
- AMI 解锁（`setup_var.efi AmiSetupFormSetVar:0x00=1`，会写 NVRAM）永远不自动执行，只保留为手动的 `unlock-ami.nsh`。
- 私有 BIOS 镜像、提取的 HII 数据和预览标记（`inputs/`、`oem-preview.bin`、`ZEDK_*PREVIEW`）不得进入 git 或 zip。OEM 预览只接受 SHA-256 为 `e0e2c51da5b47b19809867339d331a341de84e5443b39870c4936ea0cab0454e` 的 ASUS M6501RMAS.313。
- 未知厂商字符串保留英文。命令名、参数、GUID、变量名和格式占位符永不翻译；测试会检查占位符、命令语法、MAN 键和 SFO 输出。
- USB 串口（`serial-console-usb.nsh`）沿用上游的实验性状态，未在硬件上验证。
- 更新文档里的测试结论时，README.md 与 docs/VALIDATION.md 要保持一致，不写未经验证的结论。
