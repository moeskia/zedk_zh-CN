#!/usr/bin/env python3
"""Freeze native Shell and auxiliary-tool translation inventories."""
import argparse
import concurrent.futures
import hashlib
import json
import re
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

from localize_sources import c_literals, digest, patched_text, read_pinned_source, read_source, rust_literals, translate_docs, translate_literals, translate_uni, uni_entries
from uefi_text import plain_cells

REPO = Path(__file__).resolve().parents[1]
EDK = REPO / 'dependencies/edk2'
MEMORY = Path(tempfile.gettempdir()) / 'zedk-shell-translation-memory.json'
KEEP = {'ACPI', 'AMD', 'ANSI', 'ASCII', 'BIOS', 'CPU', 'CRC', 'DMA', 'DXE', 'EDK', 'EFI', 'FAT', 'FTDI', 'GOP', 'GUID', 'HII', 'HTTP', 'HTTPS', 'ID', 'IP', 'IPv4', 'IPv6', 'ISA', 'ISO', 'MAC', 'MMIO', 'NVRAM', 'OEM', 'PCI', 'PCIe', 'PCIE', 'PCD', 'RAM', 'ROM', 'SATA', 'SCSI', 'SMBIOS', 'SSL', 'TCP', 'TFTP', 'TLS', 'UART', 'UDP', 'UEFI', 'USB', 'UTF', 'UTF8', 'VFR', 'VT', 'VLAN', 'XML', 'XSD', 'RSA', 'SHA', 'TPM', 'MHz', 'GHz', 'KiB', 'MiB', 'GiB', 'KB', 'MB', 'GB', 'Shell', 'shell', 'setup_var.efi'}
WORDS = {'Yes': '是', 'No': '否', 'Unknown': '未知', 'None': '无', 'Other': '其他', 'Enabled': '已启用', 'Disabled': '已禁用', 'Enable': '启用', 'Disable': '禁用', 'Error': '错误', 'ERROR': '错误', 'Warning': '警告', 'WARNING': '警告', 'Success': '成功', 'Failed': '失败', 'Not Present': '不存在', 'Not Installed': '未安装', 'Not Available': '不可用', 'Not Supported': '不支持', 'Reserved': '保留', 'Invalid': '无效', 'Default': '默认', 'Current': '当前', 'Address': '地址', 'Length': '长度', 'Size': '大小', 'Description': '说明', 'Type': '类型', 'Version': '版本', 'Handle': '句柄', 'Status': '状态', 'Name': '名称', 'Value': '值', 'Device': '设备', 'Driver': '驱动程序', 'Memory': '内存', 'Configuration': '配置', 'Read Only': '只读', 'Read/Write': '读写'}
WORDS.update({'NOTES:': '注意事项：', 'NOTES': '注意事项', 'EXAMPLES:': '示例：', 'EXAMPLES': '示例', 'OPTIONS': '选项', 'DESCRIPTION': '说明', 'Usage:': '用法：', 'Note:': '注意：', 'Example:': '示例：'})
WORDS.update({'True': 'True', 'False': 'False', 'Handle Number': '句柄编号', 'Handle should point to controller.': '句柄应指向控制器。', 'Option Index': '选项索引', 'Bus': '总线', 'Child': '子设备', 'Exclusive': '独占', 'Lang': 'Lang', 'File': 'File', 'No Line to Paste': '没有可粘贴的行', 'Nothing to Cut': '没有可剪切的内容', 'Go To Line:': '转到行：', 'No Such Line': '该行不存在', '%d Lines Read': '已读取 %d 行', '%d Lines Written': '已写入 %d 行', 'Offset %X | Size %X': '偏移 %X | 大小 %X', 'Invalid Offset + Size': '偏移与大小之和无效', 'Block Device to Open:': '要打开的块设备：', 'First Block No.:': '起始块编号：', 'Media present': '介质已连接', 'Media disconnected': '介质已断开', 'Media state unknown': '介质状态未知', 'Could not OpenProtocol %u: %r': '无法打开协议 %u：%r', 'File modified. Save (Yes/No/Cancel) ?': '文件已修改。是否保存（Y=是/N=否/C=取消）？', 'File exists. Overwrite (Yes/No/Cancel) ?': '文件已存在。是否覆盖（Y=是/N=否/C=取消）？', 'Find Next (Yes/No) ?': '是否继续查找（Y=是/N=否）？', 'Replace (Yes/No/All/Cancel) ?': '是否替换（Y=是/N=否/A=全部/C=取消）？', 'Dangerous to save disk/mem buffer. Save (Yes/No/Cancel) ?': '保存磁盘或内存缓冲区存在风险。是否保存（Y=是/N=否/C=取消）？', 'Buffer modified. Save (Yes/No/Cancel) ?': '缓冲区已修改。是否保存（Y=是/N=否/C=取消）？'})
WORDS.update({'ACPI Table Header': 'ACPI 表头', 'Cache Resource': '缓存资源', 'TLB Resource': 'TLB 资源', 'Generic Resource': '通用资源', 'Memory Controller': '内存控制器', 'Node Interface': '节点接口', 'Node Interrupt [%d]': '节点中断 [%d]', 'Node Structure': '节点结构', 'Arm PMU node': 'Arm PMU 节点', 'Debug Device Info': '调试设备信息', 'Injection Instruction Entry': '注入指令项', 'Serialization Action': '序列化操作', 'S3 Performance Table Pointer Record': 'S3 性能表指针记录', 'FPDT S3 Resume Record': 'FPDT S3 恢复记录', 'FPDT S3 Suspend Record': 'FPDT S3 挂起记录', 'Firmware Basic Boot Performance Table': '固件基本启动性能表', 'FPDT Boot Performance Table': 'FPDT 启动性能表', 'FPDT Boot Performance Pointer Record': 'FPDT 启动性能指针记录', 'FPDT S3 Performance Table Pointer Record': 'FPDT S3 性能表指针记录', 'FPDT Performance Record': 'FPDT 性能记录', 'GT Block': 'GT 块', 'GT Block Timer': 'GT 块计时器', 'Arm Generic Watchdog': 'Arm 通用看门狗', 'IA-32 Architecture Machine Check Exception Error source.': 'IA-32 架构机器检查异常错误源。', 'IA-32 Architecture Machine Check Bank Structure': 'IA-32 架构机器检查组结构', 'IA-32 Architecture Machine Check Exception': 'IA-32 架构机器检查异常', 'IA-32 Architecture Corrected Machine Check': 'IA-32 架构已更正机器检查', 'IA-32 Architecture Non-Maskable Interrupt': 'IA-32 架构不可屏蔽中断', 'PCI Express RootPort AER Structure': 'PCI Express 根端口 AER 结构', 'PCI Express Device AER Structure': 'PCI Express 设备 AER 结构', 'PCI Express Bridge AER Structure': 'PCI Express 桥接器 AER 结构', 'Generic Hardware Error Source Structure': '通用硬件错误源结构', 'Generic Hardware Error Source V2 Structure': '通用硬件错误源 V2 结构', 'IA-32 Architecture Deferred Machine Check': 'IA-32 架构延迟机器检查', 'Memory Proximity Domain Attributes Structure': '内存邻近域属性结构', 'System Locality Latency and Bandwidth Information Structure': '系统局部性延迟和带宽信息结构', 'Memory Side Cache Information Structure': '内存侧缓存信息结构', 'ID Mapping [%d]': 'ID 映射 [%d]', 'SMMUv1 or SMMUv2 Node': 'SMMUv1 或 SMMUv2 节点', 'Context Interrupts Array [%d]': '上下文中断数组 [%d]', 'PMU Interrupts Array [%d]': 'PMU 中断数组 [%d]', 'SMMUV3 Node': 'SMMUv3 节点', 'ITS Node': 'ITS 节点', 'GIC ITS Identifier Array [%d]': 'GIC ITS 标识符数组 [%d]', 'Named Component Node': '命名组件节点', 'Root Complex Node': '根复合体节点', 'PMCG Node': 'PMCG 节点', 'Mem range Descriptor [%d]': '内存范围描述符 [%d]', 'RMR Node': 'RMR 节点', 'IORT Node Header': 'IORT 节点头', 'GIC MSI Frame': 'GIC MSI 帧', 'GIC ITS': 'GIC ITS', 'IO APIC': 'IO APIC', 'INTERRUPT SOURCE OVERRIDE': '中断源覆盖', 'PROCESSOR LOCAL APIC': '处理器本地 APIC', 'PROCESSOR LOCAL X2APIC': '处理器本地 X2APIC', 'LOCAL x2APIC NMI': '本地 x2APIC NMI', 'CORE PIC': '核心 PIC', 'LIO PIC': 'LIO PIC', 'HT PIC': 'HT PIC', 'EIO PIC': 'EIO PIC', 'MSI PIC': 'MSI PIC', 'BIO PIC': 'BIO PIC', 'LPC PIC': 'LPC PIC', 'PCI Configuration Space': 'PCI 配置空间', 'Subspace Type 0': '子空间类型 0', 'Subspace Type 1': '子空间类型 1', 'Subspace Type 2': '子空间类型 2', 'Subspace Type 3': '子空间类型 3', 'Subspace Type 4': '子空间类型 4', 'Subspace Type 5': '子空间类型 5', 'Processor Hierarchy Node Structure': '处理器层级节点结构', 'Cache Type Structure': '缓存类型结构', 'PCC Descriptor Entry': 'PCC 描述符项', 'RIMT Node [%d]': 'RIMT 节点 [%d]', 'Not Required': '不需要', 'Not Supported': '不支持', 'PCIe Root Complex': 'PCIe 根复合体', 'Platform Device': '平台设备', 'IOMMU': 'IOMMU', 'Unknown': '未知', 'Valid': '有效', 'Invalid': '无效', 'Required': '需要', 'Supported': '支持', 'Platform': '平台', 'RIMT Node Header': 'RIMT 节点头', 'GICC Affinity Structure [%d]': 'GICC 亲和性结构 [%d]', 'GIC ITS Affinity Structure [%d]': 'GIC ITS 亲和性结构 [%d]', 'Generic Initiator Affinity Structure [%d]': '通用发起端亲和性结构 [%d]', 'Memory Affinity Structure [%d]': '内存亲和性结构 [%d]', 'APIC/SAPIC Affinity Structure [%d]': 'APIC/SAPIC 亲和性结构 [%d]', 'X2APIC Affinity Structure [%d]': 'X2APIC 亲和性结构 [%d]', 'Start Method Specific Parameters for Arm SMC': 'Arm SMC 启动方法专用参数', 'Start Method Specific Parameters for Arm FF-A': 'Arm FF-A 启动方法专用参数', 'TPM2 Log Area': 'TPM2 日志区域'})
COMMANDS = {'alias', 'attrib', 'bcfg', 'cd', 'cls', 'comp', 'connect', 'cp', 'date', 'dblk', 'devices', 'devtree', 'dh', 'disconnect', 'dmem', 'dmpstore', 'drivers', 'drvcfg', 'drvdiag', 'echo', 'edit', 'eficompress', 'efidecompress', 'else', 'endfor', 'endif', 'exit', 'for', 'getmtc', 'goto', 'help', 'hexedit', 'if', 'ifconfig', 'load', 'loadpcirom', 'ls', 'map', 'memmap', 'mkdir', 'mm', 'mode', 'mv', 'openinfo', 'parse', 'pause', 'pci', 'ping', 'ping6', 'reconnect', 'reset', 'rm', 'sermode', 'set', 'setsize', 'setvar', 'shift', 'smbiosview', 'stall', 'time', 'timezone', 'touch', 'type', 'unload', 'ver', 'vol', 'myscript', 'myscript1', 'myscript2', 'InputCh'}
COMMANDS.add('then')
WORDS.update({'Minimal': '最小', 'Scripting': '脚本', 'Basic': '基本', 'Interactive': '交互', 'Mask': '掩码', 'Global': '全局', 'Source': '源', 'Producer': '生成方', 'Reference': '引用', 'Associativity': '相联度', 'Alpha': 'Alpha', 'Thunderbolt': '雷电', 'Master': '主控', 'Not': '不'})
PROTECT = re.compile(r'%(?:[-+ #0]*[\d*]*(?:\.[\d*]+)?(?:hh|ll|[hlLz])?[a-zA-Z%])|\{[^{}]*\}|<[A-Za-z_][^<>\n]*>|\b(?:[A-Za-z_][A-Za-z0-9]*_[A-Za-z0-9_]+|[a-z][a-z0-9]*[A-Z][A-Za-z0-9]*|[A-Z][a-z]+[A-Z][A-Za-z0-9]*|[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}|0[xX][0-9a-fA-F]+)\b|(?<!\w)--?[A-Za-z][A-Za-z0-9_-]*(?:=[A-Za-z0-9_]+)?|\b[A-Za-z_][A-Za-z0-9_]*\.(?:efi|nsh|man|txt|bin|rom|zip|log)\b|^File[0-9]*(?=s*[-:])|\b[A-Z][A-Z0-9_]{1,}\b')
PROTECT = re.compile(PROTECT.pattern + r'|(?<!\w)-\?|(?<!\w)exist\(s\)(?!\w)|\b(?:hd|cd|fp|exist|edit|hexedit|ifconfig6?|ping6|acpiview)\b|\[[yYnN]/[yYnN]\]| {2,}|(?<=%[HENVB])(?i:' + '|'.join(sorted(COMMANDS, key=len, reverse=True)) + r')(?![A-Za-z0-9_])')
FORMAT_TOKEN = re.compile(r'%%[A-Z]|%(?:[-+ #0,]*[\d*]*(?:\.[\d*]+)?(?:hh|ll|[hlLz])?[a-zA-Z%])')


def protocol_uni_tokens(source):
    tables = re.findall(r'GUID_INFO_BLOCK\s+\w+\[\]\s*=\s*\{(.*?)\n\};', source, re.S)
    return set(re.findall(r'STRING_TOKEN\s*\(\s*(\w+)\s*\)', ''.join(tables)))


def sfo_literals(source):
    table = re.search(r'\*FullNameEfiMemory\[\]\s*=\s*\{(.*?)\n\};', source, re.S)
    return {value for _, _, value, _ in c_literals(table[1])} if table else set()


def format_cells(text):
    def width(match):
        token = match[0]
        if token.startswith('%%'):
            return ''
        if token in {'%N', '%H', '%E', '%B', '%V'}:
            return ''
        size = re.search(r'\d+', token)
        return ' ' * (int(size[0]) if size else 0)
    return plain_cells(FORMAT_TOKEN.sub(width, text))


def preserve_layout(source, translated):
    """Retain fixed console columns and the complete width of padded overlays."""
    if re.sub(r'\s+', '', source) == re.sub(r'\s+', '', translated):
        return source
    original = source.splitlines(keepends=True)
    localized = translated.splitlines(keepends=True)
    if len(original) != len(localized):
        raise ValueError('Translation changed line boundaries')
    output = []
    for old, new in zip(original, localized):
        if re.sub(r'\s+', '', old) == re.sub(r'\s+', '', new):
            output.append(old)
            continue
        ending = old[len(old.rstrip('\r\n')):]
        old = old.rstrip('\r\n')
        new = new.rstrip('\r\n')
        # Match format tokens, not their translated labels, to keep numeric columns.
        old_tokens = list(FORMAT_TOKEN.finditer(old))
        new_tokens = list(FORMAT_TOKEN.finditer(new))
        if [m[0] for m in old_tokens] == [m[0] for m in new_tokens]:
            for index in range(len(old_tokens)):
                anchor = old_tokens[index].start()
                before = old[:anchor]
                if not re.search(r'(?:\S {2,}|\.{2,})[^%]*$', before):
                    continue
                start = list(FORMAT_TOKEN.finditer(new))[index].start()
                prefix = new[:start]
                prefix = re.sub(r'[ .]+$', '', prefix)
                prefix = re.sub(r'\.{2,}(?=[:：])', '', prefix)
                suffix = '0x' if prefix.endswith('0x') else ''
                if suffix:
                    prefix = prefix[:-2].rstrip()
                gap = format_cells(before) - format_cells(prefix) - format_cells(suffix)
                new = prefix + ' ' * max(0, gap) + suffix + new[start:]
        padding = re.search(r' +$', old)
        if padding and len(padding[0]) >= 2:
            new = new.rstrip(' ')
            gap = format_cells(old) - format_cells(new)
            if gap < 0:
                raise ValueError('Translation exceeds fixed-width console field')
            new += ' ' * gap
        output.append(new + ending)
    return ''.join(output)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def technical(text):
    stripped = text.strip()
    if not re.search('[A-Za-z]{2}', stripped):
        return True
    if stripped in WORDS:
        return False
    if stripped in {'True', 'False', 'File', 'File1', 'File2', 'EDIDDiscovered', 'EDIDActive', 'exist(s)'} or re.fullmatch(r'(?:Boot|Driver|Key)%[0-9A-Fa-fxl]+|(?:Debug|Driver|Install|Network)\d+(?:Commands)?|[a-z]{1,3}\*', stripped):
        return True
    if stripped in KEEP or re.fullmatch(r'[A-Z][A-Z0-9_./+()-]*', stripped):
        return True
    if re.fullmatch(r'[a-z][a-z0-9_-]*|[A-Za-z0-9_]+\.(?:efi|nsh|man|txt)|[A-Za-z_][A-Za-z0-9]*_[A-Za-z0-9_]+', stripped):
        return True
    if re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.]*', stripped) and re.search(r'[a-z0-9][A-Z]', stripped):
        return True
    if re.fullmatch(r'[%0-9A-Fa-fxX+.:\s\[\]{}()<>/\\|*?=~-]+', stripped):
        return True
    return False


def shell_sources():
    roots = [EDK / 'ShellPkg/Application/Shell/Shell.inf']
    roots += sorted((EDK / 'ShellPkg/Library').glob('*/*.inf'))
    roots = [p for p in roots if 'CEntryLib' not in p.name]
    sources = set()
    for path in roots:
        _, text, _ = read_source(path)
        section = ''
        for line in text.splitlines():
            value = line.split('#', 1)[0].strip()
            if value.startswith('['):
                section = value
            elif section.startswith('[Sources') and value and not value.startswith('!'):
                source = path.parent / value.split('|')[0].strip()
                if source.suffix in {'.c', '.uni'} and source.is_file():
                    sources.add(source.resolve())
    return sorted(sources)


def protect(text):
    protected = []
    def keep(match):
        value = match.group()
        if value in WORDS and not re.fullmatch(r'File\d*', value):
            return value
        protected.append(value)
        return f'QQP{len(protected)-1:04d}PQQ'
    result = PROTECT.sub(keep, text)
    for word in sorted(KEEP, key=len, reverse=True):
        result = re.sub(r'(?<![A-Za-z0-9_])' + re.escape(word) + r'(?![A-Za-z0-9_])', keep, result)
    return result, protected


def restore(text, protected):
    if '\n' in text or '\r' in text:
        raise ValueError('Translation unexpectedly changed line boundaries')
    order = re.findall(r'QQP(\d{4})PQQ', re.sub(r'\s+', '', text), re.I)
    if order != [f'{i:04d}' for i in range(len(protected))]:
        raise ValueError('Translation changed protected token order')
    for i, value in enumerate(protected):
        pattern = r'Q\s*Q\s*P\s*' + r'\s*'.join(f'{i:04d}') + r'\s*P\s*Q\s*Q'
        if not re.search(pattern, text, re.I):
            raise ValueError('Translation lost a protected token')
        text = re.sub(pattern, lambda _: value, text, flags=re.I)
    if re.search(r'QQP\d|ZXQ\d', text):
        raise ValueError('Unresolved translation marker')
    if not re.search(r'\w', text):
        raise ValueError('Translation lost all prose')
    for old, new in [('外壳', 'Shell'), ('壳牌', 'Shell'), ('壳程序', 'Shell'), ('句法', '语法'), ('引导', '启动'), ('驾驶员', '驱动程序'), ('驱动器程序', '驱动程序'), ('协议句柄', '协议句柄'), ('倾倒', '转储'), ('十六进制转储', '十六进制转储')]:
        text = text.replace(old, new)
    return text.strip()


def request_translation(text):
    url = 'https://translate.googleapis.com/translate_a/single?' + urllib.parse.urlencode({'client': 'gtx', 'sl': 'en', 'tl': 'zh-CN', 'dt': 't', 'q': text})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(url, timeout=35) as response:
                data = json.load(response)
            return ''.join(item[0] for item in data[0] if item[0])
        except Exception:
            if attempt == 4:
                raise
            time.sleep(2 * (attempt + 1))


def translate_batch(lines):
    prepared = [protect(line) for line in lines]
    joined = '\n\n'.join(f'ZXQ{i:05d}QXZ {text}' for i, (text, _) in enumerate(prepared))
    result = request_translation(joined)
    parts = re.split(r'Z\s*X\s*Q\s*(\d{5})\s*Q\s*X\s*Z', result, flags=re.I)
    if len(parts) != 2 * len(lines) + 1:
        return [restore(request_translation(value), protected) for value, protected in prepared]
    translated = {}
    for i in range(1, len(parts), 2):
        translated[int(parts[i])] = parts[i + 1].strip()
    if set(translated) != set(range(len(lines))):
        raise ValueError('Translation batch lost an entry')
    output = []
    for i, (value, protected) in enumerate(prepared):
        try:
            output.append(restore(translated[i], protected))
        except ValueError:
            try:
                output.append(restore(request_translation(value), protected))
            except ValueError:
                chunks = re.split(r'QQP(\d{4})PQQ', value)
                parts = []
                for j, chunk in enumerate(chunks):
                    if j % 2:
                        parts.append(protected[int(chunk)])
                    elif chunk.strip() and not technical(chunk):
                        parts.append(request_translation(chunk).strip())
                    else:
                        parts.append(chunk)
                output.append(''.join(parts))
    return output


def translatable_lines(text):
    synopsis = False
    section = ''
    for line in text.splitlines(keepends=True):
        core = line.rstrip('\r\n')
        stripped = core.strip()
        if stripped.startswith('.TH '):
            title = re.match(r'^\.TH\s+\S+\s+\d+\s+"(.*)"\s*$', stripped)
            if title:
                yield title[1]
            continue
        if stripped.startswith('.SH '):
            if stripped.startswith('.SH '):
                section = stripped[4:].strip()
                synopsis = section == 'SYNOPSIS'
            continue
        if synopsis or not stripped or technical(stripped):
            continue
        first = stripped.split()[0]
        if (section == 'EXAMPLES' and first in COMMANDS) or stripped.startswith(':') or ':=' in stripped:
            continue
        if re.match(r'^(?:Shell>|fs[0-9a-z]+:|[A-Za-z]:\\|>\s|[A-Z_]+\s*=)', stripped, re.I):
            continue
        yield stripped


def translate_text(text, memory):
    out = []
    eligible = set(translatable_lines(text))
    for line in text.splitlines(keepends=True):
        core = line.rstrip('\r\n')
        stripped = core.strip()
        title = re.match(r'^(\s*\.TH\s+\S+\s+\d+\s+)"(.*)"(\s*)$', core)
        if title:
            out.append(title[1] + '"' + memory[title[2]] + '"' + title[3] + line[len(core):])
        elif stripped in eligible:
            left = core[:len(core)-len(core.lstrip())]
            right = core[len(core.rstrip()):]
            out.append(left + memory[stripped] + right + line[len(core):])
        else:
            out.append(line)
    result = ''.join(out).replace('面具', '掩码')
    if re.search(r'\bArm\b', text):
        result = result.replace('臂', 'Arm')
    if re.search(r'\bMaster\b', text):
        result = result.replace('大师', '主控')
    if re.search(r'\bGlobal\b', text):
        result = result.replace('全球', '全局')
    return preserve_layout(text, result)


def generate(target):
    catalog = {'target': target, 'source_commit': 'b7a715f7c03c45c6b4575bf88596bfd79658b8ce' if target == 'edk2' else 'f36c98be3b2d8541bfb18800baaa734802fab888' if target == 'setup-var' else 'caa3b11', 'translation_method': 'Machine-assisted translation; frozen offline resources with protected command syntax and format placeholders.', 'uni': {}, 'literals': {}, 'docs': {}, 'sha256': {}, 'localized_sha256': {}, 'literal_exemptions': {}}
    if target == 'edk2':
        root = EDK
        paths = shell_sources()
    elif target == 'setup-var':
        root = REPO / 'dependencies/setup_var.efi'
        paths = sorted((root / 'src').glob('*.rs'))
    else:
        root = REPO
        paths = sorted((root / 'src/efi/Zedk/UnloadUUID').glob('*.uni')) + [root / 'src/efi/Zedk/UnloadUUID/UnloadUUID.c', root / 'src/efi/Edk2PlatformDrivers/FtdiUsbSerialDxe/ComponentName.c', root / 'src/efi/Edk2PlatformDrivers/FtdiUsbSerialDxe/FtdiUsbSerialDriver.c']
    original = {}
    all_values = []
    protocol_tokens = set()
    if target == 'edk2':
        _, source, _ = read_pinned_source(root, catalog['source_commit'], 'ShellPkg/Library/UefiHandleParsingLib/UefiHandleParsingLib.c')
        protocol_tokens = protocol_uni_tokens(source)
    for path in paths:
        relative = path.relative_to(root).as_posix()
        raw, text, encoding = read_pinned_source(root, catalog['source_commit'], relative)
        original[relative] = (raw, text, encoding)
        if path.suffix == '.uni':
            values = {token: strings['en-US'] for token, strings, _, _ in uni_entries(text)}
            catalog['uni'][relative] = values
            all_values.extend(values.values())
        else:
            values = {}
            exemptions = {}
            body = text[:text.index('pub fn test_functions()')] if path.name == 'args.rs' else text
            iterator = rust_literals(body) if path.suffix == '.rs' else c_literals(body)
            for start, end, value, prefix in iterator:
                acpi_narrow = target == 'edk2' and relative.startswith('ShellPkg/Library/UefiShellAcpiViewCommandLib/') and path.suffix == '.c'
                if (prefix == '' and not acpi_narrow) or not re.search('[A-Za-z]{2}', value):
                    continue
                if path.suffix == '.c' and re.match(r'\s*#\s*include\b', body[body.rfind('\n', 0, start) + 1:start]):
                    exemptions[value] = 'Source include path; retained exactly.'
                    continue
                if value in sfo_literals(body):
                    exemptions[value] = 'SFO memory-type name; public interface retained exactly.'
                    continue
                if technical(value):
                    exemptions[value] = 'Command, protocol, identifier, data format, or nonprose label.'
                    continue
                if path.suffix == '.c' and (value.strip().lower() in {command.lower() for command in COMMANDS} or (path.name == 'UefiShellBcfgCommandLib.c' and value in {'Boot', 'Driver'})):
                    exemptions[value] = 'Command name or NVRAM variable-name prefix; public interface retained.'
                    continue
                if path.suffix == '.c' and re.search(r'(?:Stri?Cmp|Strni?Cmp|StrStr|RegisterCommandName)\s*\([^;{}]*$', body[max(0, start-160):start], re.S):
                    exemptions[value] = 'Compared or registered command syntax; public interface retained.'
                    continue
                values[value] = value
            if values:
                catalog['literals'][relative] = values
                all_values.extend(values)
            if exemptions:
                catalog['literal_exemptions'][relative] = exemptions
            if target == 'setup-var' and path.name == 'utils.rs':
                enum = re.search(r'pub enum UEFIStatusErrorCode\s*\{(.*?)\n\}', text, re.S).group(1)
                docs = re.findall(r'(?:    ///[^\n]*\n)+', enum)
                for source in docs:
                    message = ' '.join(line.strip()[4:] for line in source.splitlines())
                    catalog['docs'].setdefault(relative, {})[source] = message
                    all_values.append(message)
    memory = json.loads(MEMORY.read_text(encoding='utf-8')) if MEMORY.exists() else {}
    frozen_path = REPO / 'i18n' / ('native-shell.json' if target == 'edk2' else f'native-shell-{target}.json')
    if frozen_path.exists():
        frozen = json.loads(frozen_path.read_text(encoding='utf-8'))
        if frozen['source_commit'] == catalog['source_commit']:
            for kind in ('uni', 'literals'):
                for relative, entries in frozen[kind].items():
                    for key, translated in entries.items():
                        source = key if kind == 'literals' else next(values['en-US'] for token, values, _, _ in uni_entries(original[relative][1]) if token == key)
                        if len(source.splitlines()) == len(translated.splitlines()):
                            memory.update((left.strip(), right.strip()) for left, right in zip(source.splitlines(), translated.splitlines()))
            catalog['previous_sha256'] = frozen.get('previous_sha256', {})
            catalog['patch_sha256'] = frozen.get('patch_sha256', {})
    memory.update(WORDS)
    memory['%NPress %HESC%N in %d seconds to skip %Estartup.nsh%N or any other key to continue.'] = '%N按%HESC%N键可在%d秒倒计时期间跳过%Estartup.nsh%N；按其他任意键继续。'
    for source in list(memory):
        translated = memory[source]
        if '\n' in translated or '\r' in translated or re.findall(r'%(?:[-+ #0]*[\d*]*(?:\.[\d*]+)?(?:hh|ll|[hlLz])?[a-zA-Z%])', source) != re.findall(r'%(?:[-+ #0]*[\d*]*(?:\.[\d*]+)?(?:hh|ll|[hlLz])?[a-zA-Z%])', translated) or (re.match(r'^File[0-9]*\s*[-:]', source) and re.findall(r'\bFile\d*\b', source) != re.findall(r'\bFile\d*\b', translated)):
            del memory[source]
    required = sorted({line for value in all_values for line in translatable_lines(value)} - set(memory))
    batches = []
    batch = []
    size = 0
    for line in required:
        length = len(protect(line)[0].encode('utf-8')) + 30
        if batch and size + length > 2600:
            batches.append(batch)
            batch = []
            size = 0
        batch.append(line)
        size += length
    if batch:
        batches.append(batch)
    print(f'{target}: {len(paths)} source files, {len(required)} new prose lines, {len(batches)} translation batches', flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as executor:
        futures = {executor.submit(translate_batch, batch): batch for batch in batches}
        for i, future in enumerate(concurrent.futures.as_completed(futures), 1):
            memory.update(zip(futures[future], future.result()))
            write_json(MEMORY, memory)
            if i % 10 == 0 or i == len(batches):
                print(f'Translation batches: {i}/{len(batches)}', flush=True)
    for relative, values in catalog['uni'].items():
        for key, value in values.items():
            fixed = 'SFO' in key or (relative.endswith('/UefiHandleParsingLib.uni') and key in protocol_tokens)
            values[key] = value if fixed else translate_text(value, memory)
    for relative, values in catalog['literals'].items():
        for key in values:
            values[key] = translate_text(key, memory)
    for relative, values in catalog['docs'].items():
        for source, message in values.items():
            values[source] = '    /// ' + translate_text(message, memory) + '\n'
    affected = set(catalog['uni']) | set(catalog['literals']) | set(catalog['docs'])
    for relative in sorted(affected):
        raw, text, encoding = original[relative]
        catalog['sha256'][relative] = digest(raw)
        if relative in catalog['uni']:
            text = translate_uni(text, catalog['uni'][relative])
        if relative in catalog['literals']:
            text = translate_literals(text, catalog['literals'][relative], relative.endswith('.rs'))
        text = translate_docs(text, catalog['docs'].get(relative, {}))
        catalog['localized_sha256'][relative] = digest(text.encode(encoding))
        if target == 'edk2':
            final = patched_text(relative, text)
            if final != text.replace('\r\n', '\n'):
                catalog.setdefault('patched_sha256', {})[relative] = digest(final.encode(encoding))
    path = frozen_path
    for relative in catalog.get('patch_sha256', {}):
        raw, source, encoding = read_pinned_source(root, catalog['source_commit'], relative)
        catalog['patch_sha256'][relative] = {'source': digest(raw), 'patched': digest(patched_text(relative, source).encode(encoding))}
    write_json(path, catalog)
    print(f'Frozen catalog: {path}', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('target', choices=['edk2', 'setup-var', 'zedk'])
    generate(parser.parse_args().target)
