# 第三方来源及许可

| 内容 | 来源 | 许可 |
| --- | --- | --- |
| zedk 原始构建与工具 | Christian Kohlschütter，kohlschuetter/zedk | Apache-2.0，见根目录 LICENSE / NOTICE |
| TianoCore EDK II | kohlschuetter/edk2、tianocore/edk2 | BSD-2-Clause-Patent；组件文件中的独立声明继续适用 |
| setup_var.efi | kohlschuetter/setup_var.efi、datasone/setup_var.efi | MIT 或 Apache-2.0 |
| setup_var 静态链接的 ucs2 0.3.3 | rust-osdev/ucs2-rs；通过 uefi 0.34.1 引入 | MPL-2.0，见 licenses/ucs2-MPL-2.0.txt；源码获取方式见下文 |
| FTDI USB 串口驱动 | zedk 引入的 Edk2PlatformDrivers | 保留原始源码声明与 NOTICE.edk2platforms |
| 中文字体与动态汉化移植 | moeskia/UniversalAMDFormBrowser_zh-CN | MIT，见 licenses/LOCALIZATION-MIT.txt |
| GNU Unifont 18.0.01 | GNU Unifont 项目 | SIL OFL 1.1 / GPL 字体嵌入例外，见 FONT-COPYRIGHT-Unifont.txt、FONT-LICENSE-Unifont.txt |
| OEM 预览提取依赖 uefi_firmware 1.17 | theopolis/uefi-firmware-parser | BSD-3-Clause；按需由用户 Python 环境安装，不嵌入正式 EFI |

正式构建复制 EDK II、setup_var 及 FTDI 的许可文本。私有厂商 BIOS、提取的原始 HII 数据和模拟配置不在公开源码或正式包中分发。

setup_var.efi 中的 ucs2 0.3.3 未经本项目修改，其源代码受 Mozilla Public License 2.0 许可。可免费获取与 Cargo.lock 对应的完整源码包：
https://static.crates.io/crates/ucs2/ucs2-0.3.3.crate
（SHA-256：`df79298e11f316400c57ec268f3c2c29ac3c4d4777687955cd3d4f3a35ce7eba`）。
上游源码仓库：https://github.com/rust-osdev/ucs2-rs 。接收者对该源码享有 MPL-2.0 授予的权利；其他组件的许可不改变这些权利。
