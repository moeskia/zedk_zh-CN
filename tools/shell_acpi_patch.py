#!/usr/bin/env python3
"""Generate UTF-8 display fixes for ACPI View output."""
import json

from localize_sources import translate_literals
from shell_make_patches import EDK, REPO, edk_source, replace_once, write_patch


def localized(path):
    original = edk_source(path).replace('\r\n', '\n')
    catalog = json.loads((REPO / 'i18n/native-shell.json').read_text(encoding='utf-8'))
    return translate_literals(original, catalog.get('literals', {}).get(path, {}))


def acpi_parser():
    path = 'ShellPkg/Library/UefiShellAcpiViewCommandLib/AcpiParser.c'
    original = localized(path)
    text = original
    helper = '''UINTN
EFIAPI
ZedkUtf8ToChar16 (
  IN CONST CHAR8  *Input,
  OUT CHAR16      *Output,
  IN UINTN        OutputSize
  )
{
  UINTN   Count;
  UINTN   Index;
  UINTN   Byte;
  UINTN   Needed;
  UINT32  CodePoint;
  UINT8   First;
  UINT8   Next;

  if ((Output == NULL) || (OutputSize == 0)) {
    return 0;
  }

  Count = 0;
  Index = 0;
  while ((Input != NULL) && (Input[Index] != '\\0') && (Count + 1 < OutputSize)) {
    First = (UINT8)Input[Index];
    if (First < 0x80) {
      CodePoint = First;
      Needed = 1;
    } else if ((First & 0xE0) == 0xC0) {
      CodePoint = First & 0x1F;
      Needed = 2;
    } else if ((First & 0xF0) == 0xE0) {
      CodePoint = First & 0x0F;
      Needed = 3;
    } else if ((First & 0xF8) == 0xF0) {
      CodePoint = First & 0x07;
      Needed = 4;
    } else {
      Output[Count++] = L'?';
      Index++;
      continue;
    }

    for (Byte = 1; Byte < Needed; Byte++) {
      Next = (UINT8)Input[Index + Byte];
      if ((Next == 0) || ((Next & 0xC0) != 0x80)) {
        CodePoint = 0xFFFD;
        Needed = Byte;
        break;
      }
      CodePoint = (CodePoint << 6) | (Next & 0x3F);
    }

    if (((Needed == 2) && (CodePoint < 0x80)) ||
        ((Needed == 3) && (CodePoint < 0x800)) ||
        ((Needed == 4) && (CodePoint < 0x10000)) ||
        (CodePoint > 0x10FFFF) || ((CodePoint >= 0xD800) && (CodePoint <= 0xDFFF)))
    {
      CodePoint = 0xFFFD;
    }

    if (CodePoint <= 0xFFFF) {
      Output[Count++] = (CHAR16)CodePoint;
    } else if (Count + 2 < OutputSize) {
      CodePoint -= 0x10000;
      Output[Count++] = (CHAR16)(0xD800 + (CodePoint >> 10));
      Output[Count++] = (CHAR16)(0xDC00 + (CodePoint & 0x3FF));
    } else {
      break;
    }

    Index += Needed;
  }

  Output[Count] = CHAR_NULL;
  return Count;
}

VOID
EFIAPI
AcpiPrintUtf8 (
  IN CONST CHAR8  *Text
  )
{
  CHAR16  Unicode[256];

  ZedkUtf8ToChar16 (Text, Unicode, ARRAY_SIZE (Unicode));
  Print (L"%s", Unicode);
}

STATIC
UINTN
AcpiCharWidth (
  IN CHAR16  Character
  )
{
  if (((Character >= 0x1100) && (Character <= 0x115F)) ||
      ((Character >= 0x2E80) && (Character <= 0xA4CF) && (Character != 0x303F)) ||
      ((Character >= 0xAC00) && (Character <= 0xD7A3)) ||
      ((Character >= 0xF900) && (Character <= 0xFAFF)) ||
      ((Character >= 0xFE10) && (Character <= 0xFE19)) ||
      ((Character >= 0xFE30) && (Character <= 0xFE6F)) ||
      ((Character >= 0xFF00) && (Character <= 0xFF60)) ||
      ((Character >= 0xFFE0) && (Character <= 0xFFE6)))
  {
    return 2;
  }

  return 1;
}

STATIC
VOID
AcpiPrintUtf8FieldName (
  IN CONST CHAR8  *Name,
  IN UINTN        Indent
  )
{
  CHAR16  Unicode[256];
  UINTN   Width;
  UINTN   Index;
  UINTN   FieldWidth;

  ZedkUtf8ToChar16 (Name, Unicode, ARRAY_SIZE (Unicode));
  Width = 0;
  for (Index = 0; Unicode[Index] != CHAR_NULL; Index++) {
    Width += AcpiCharWidth (Unicode[Index]);
  }

  Print (L"%*s%s", Indent, L"", Unicode);
  FieldWidth = (Indent < OUTPUT_FIELD_COLUMN_WIDTH) ? OUTPUT_FIELD_COLUMN_WIDTH - Indent : 1;
  if (Width < FieldWidth) {
    Print (L"%*s", FieldWidth - Width, L"");
  }

  Print (L" :\\n");
}

'''
    text = replace_once(text, 'STATIC UINT32  gIndent;', helper + 'STATIC UINT32  gIndent;')
    declaration = '  UINTN    OriginalAttribute;'
    if text.count(declaration) != 2:
        raise ValueError('Expected two ACPI parser name-conversion sites')
    text = text.replace(declaration, declaration + '\n  CHAR16   UnicodeName[256];')
    text = text.replace('  Offset            = 0;', '  Offset            = 0;\n  ZedkUtf8ToChar16 (AsciiName, UnicodeName, ARRAY_SIZE (UnicodeName));')
    heading = '''    Print (
      L"%*a%-*a :\\n",
      gIndent,
      "",
      (OUTPUT_FIELD_COLUMN_WIDTH - gIndent),
      AsciiName
      );'''
    if text.count(heading) != 2:
        raise ValueError('Expected two ACPI parser heading sites')
    text = text.replace(heading, '    AcpiPrintUtf8FieldName (AsciiName, gIndent);')
    start = text.index('ParseAcpi (')
    text = text[:start] + text[start:].replace('%a', '%s')
    text = text.replace('        AsciiName,', '        UnicodeName,')
    text = replace_once(text, '        Parser[Index].Length\n        );\n      continue;', '        UnicodeName,\n        Parser[Index].Length\n        );\n      continue;')
    return path, original, text


def acpi_header():
    path = 'ShellPkg/Library/UefiShellAcpiViewCommandLib/AcpiParser.h'
    original = localized(path)
    text = original
    prototype = '''UINTN
EFIAPI
ZedkUtf8ToChar16 (
  IN CONST CHAR8  *Input,
  OUT CHAR16      *Output,
  IN UINTN        OutputSize
  );

VOID
EFIAPI
AcpiPrintUtf8 (
  IN CONST CHAR8  *Text
  );

'''
    text = replace_once(text, '#define OUTPUT_FIELD_COLUMN_WIDTH  36\n', '#define OUTPUT_FIELD_COLUMN_WIDTH  36\n\n' + prototype)
    return path, original, text


def rimt_parser():
    path = 'ShellPkg/Library/UefiShellAcpiViewCommandLib/Parsers/Rimt/RimtParser.c'
    original = localized(path)
    text = original
    text = replace_once(text, '  CHAR8  *Str;', '  CONST CHAR8  *Str;')
    text = text.replace('  AsciiPrint (Str);', '  AcpiPrintUtf8 (Str);')
    text = replace_once(text, '     Str = #Active ;', '     Str = Active ;')
    text = replace_once(text, '     Str = #Inactive ;', '     Str = Inactive ;')
    return path, original, text


if __name__ == '__main__':
    write_patch('shell-acpi-utf8.patch', [acpi_parser(), acpi_header(), rimt_parser()])
