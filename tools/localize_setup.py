#!/usr/bin/env python3
"""Apply the pinned Setup source localization, session and cell-width fixes."""
import argparse
import hashlib
import json
from pathlib import Path

from localize_sources import read_source, translate_literals, translate_uni

REPO = Path(__file__).resolve().parents[1]
UI = 'MdeModulePkg/Application/UiApp/'
DE = 'MdeModulePkg/Universal/DisplayEngineDxe/'
CD = 'MdeModulePkg/Library/CustomizedDisplayLib/'
POPUP_ELLIPSIS_BEFORE = '''      GetStringOffsetWithWidth (OutputString, gMaxRowWidth, &Length);
      TempString = AllocateZeroPool ((Length + 1) * sizeof (CHAR16));'''
POPUP_ELLIPSIS_AFTER = '''      GetStringOffsetWithWidth (OutputString, gMaxRowWidth > 3 ? gMaxRowWidth - 3 : 0, &Length);
      TempString = AllocateZeroPool ((Length + 4) * sizeof (CHAR16));'''


def replace(text, old, new, count=1):
    if text.count(old) != count:
        raise ValueError(f'Expected {count} source anchors: {old[:100]!r}')
    return text.replace(old, new)


def function(text, name, replacement):
    start = text.index(name + ' (')
    start = text.rfind('\n', 0, start - 1) + 1
    opening = text.index('\n{', start) + 1
    end = text.index('\n}', opening) + 2
    return text[:start] + replacement.rstrip() + text[end:]


def popup_ellipsis(text):
    text = replace(text, POPUP_ELLIPSIS_BEFORE, POPUP_ELLIPSIS_AFTER)
    return replace(text, '      StrnCpyS (TempString, Length + 1, OutputString, Length - 3);\n      StrCatS (TempString, Length + 1, L"...");',
                   '      StrnCpyS (TempString, Length + 4, OutputString, Length);\n      StrnCatS (TempString, Length + 4, L"...", MIN (3, gMaxRowWidth));')


def structure(relative, text):
    if relative == UI + 'UiApp.inf':
        text = replace(text, '[Packages]\n', '[Packages]\n  Zedk/Zedk.dec\n')
        text = replace(text, '[Protocols]\n', '[Protocols]\n  gZedkSessionProtocolGuid                      ## CONSUMES\n')
        text = replace(text, '[Sources]\n', '[Sources]\n  ZedkUiSession.h\n')
    elif relative == UI + 'FrontPage.c':
        text = replace(text, '#include "FrontPage.h"', '#include "FrontPage.h"\n#include "ZedkUiSession.h"')
        text = replace(text, '  HiiHandle = ExportFonts ();\n  ASSERT (HiiHandle != NULL);', '  HiiHandle = NULL;\n  if (ZedkUiSession () == NULL) {\n    HiiHandle = ExportFonts ();\n    ASSERT (HiiHandle != NULL);\n  }')
        text = replace(text, '  HiiRemovePackages (HiiHandle);', '  if (HiiHandle != NULL) {\n    HiiRemovePackages (HiiHandle);\n  }')
    elif relative == UI + 'FrontPageCustomizedUiSupport.c':
        text = replace(text, '#include "FrontPageCustomizedUiSupport.h"', '#include "FrontPageCustomizedUiSupport.h"\n#include "ZedkUiSession.h"')
        text = replace(text, '#define FRONT_PAGE_KEY_LANGUAGE  0x1002', '#define FRONT_PAGE_KEY_LANGUAGE  0x1002\n#define FRONT_PAGE_KEY_SHELL     0x1003')
        text = function(text, 'LanguageChangeHandler', '''EFI_STATUS
LanguageChangeHandler (
  IN EFI_IFR_TYPE_VALUE *Value
  )
{
  return ((Value != NULL) && (Value->u8 == 0)) ? EFI_SUCCESS : EFI_INVALID_PARAMETER;
}''')
        text = function(text, 'UiCreateLanguageMenu', '''VOID
UiCreateLanguageMenu (
  IN EFI_HII_HANDLE HiiHandle,
  IN VOID           *StartOpCodeHandle
  )
{
  VOID *Options;

  gCurrentLanguageIndex = 0;
  Options = HiiAllocateOpCodeHandle ();
  if (Options == NULL) {
    return;
  }
  HiiCreateOneOfOptionOpCode (Options, STRING_TOKEN (STR_ZEDK_LANGUAGE_NAME), EFI_IFR_OPTION_DEFAULT, EFI_IFR_NUMERIC_SIZE_1, 0);
  HiiCreateOneOfOpCode (StartOpCodeHandle, FRONT_PAGE_KEY_LANGUAGE, 0, 0,
    STRING_TOKEN (STR_LANGUAGE_SELECT), STRING_TOKEN (STR_LANGUAGE_SELECT_HELP),
    EFI_IFR_FLAG_READ_ONLY, EFI_IFR_NUMERIC_SIZE_1, Options, NULL);
  HiiFreeOpCodeHandle (Options);
}''')
        text = replace(text, '  if ((QuestionId != FRONT_PAGE_KEY_CONTINUE) &&', '  ZEDK_SESSION_PROTOCOL *Session;\n\n  if ((QuestionId != FRONT_PAGE_KEY_SHELL) &&\n      (QuestionId != FRONT_PAGE_KEY_CONTINUE) &&')
        text = replace(text, '        *ActionRequest = EFI_BROWSER_ACTION_REQUEST_EXIT;\n        break;', '        Session = ZedkUiSession ();\n        if (Session != NULL) {\n          Session->Action = ZedkSessionContinue;\n        }\n        *ActionRequest = EFI_BROWSER_ACTION_REQUEST_EXIT;\n        break;\n\n      case FRONT_PAGE_KEY_SHELL:\n        Session = ZedkUiSession ();\n        if (Session != NULL) {\n          Session->Action = ZedkSessionShell;\n          *ActionRequest = EFI_BROWSER_ACTION_REQUEST_EXIT;\n        } else {\n          *Status = EFI_UNSUPPORTED;\n        }\n        break;')
        text += '''
VOID
UiCreateShellMenu (
  IN EFI_HII_HANDLE HiiHandle,
  IN VOID           *StartOpCodeHandle
  )
{
  if (ZedkUiSession () != NULL) {
    HiiCreateActionOpCode (StartOpCodeHandle, FRONT_PAGE_KEY_SHELL,
      STRING_TOKEN (STR_ZEDK_SHELL_PROMPT), STRING_TOKEN (STR_ZEDK_SHELL_HELP),
      EFI_IFR_FLAG_CALLBACK, 0);
  }
}
'''
    elif relative == UI + 'FrontPageCustomizedUiSupport.h':
        text = replace(text, '#define __FRONTPAGE_CUSTOMIZE_UI_SUPPORT_UI_H__', '#define __FRONTPAGE_CUSTOMIZE_UI_SUPPORT_UI_H__\n\nVOID\nUiCreateShellMenu (\n  IN EFI_HII_HANDLE HiiHandle,\n  IN VOID           *StartOpCodeHandle\n  );')
    elif relative == UI + 'FrontPageCustomizedUi.c':
        text = replace(text, '  UiCreateContinueMenu (HiiHandle, StartOpCodeHandle);', '  UiCreateShellMenu (HiiHandle, StartOpCodeHandle);\n  UiCreateContinueMenu (HiiHandle, StartOpCodeHandle);')
    elif relative == UI + 'FrontPageStrings.uni':
        text += '''
#string STR_ZEDK_LANGUAGE_NAME #language en-US "Simplified Chinese"
#string STR_ZEDK_SHELL_PROMPT #language en-US "Open UEFI Shell"
#string STR_ZEDK_SHELL_HELP #language en-US "Open the Chinese UEFI Shell; enter exit to return to Setup"
'''
    elif relative == DE + 'FormDisplay.c':
        text = replace(text, '#include "FormDisplay.h"', '#include "FormDisplay.h"\n#include "ZedkSetupText.h"')
        text = replace(text, 'Index++, Count = Count + IncrementValue', 'Count = Count + ZedkCharColumns (String[Index], IncrementValue), Index++')
        text = replace(text, 'GlyphOffset = GlyphOffset + *GlyphWidth;', 'GlyphOffset = (UINT16)(GlyphOffset + ZedkCharColumns (InputString[*Index + StrOffset], *GlyphWidth));')
        text = replace(text, '  if ((StrOffset == 0) && (InputString[*Index + StrOffset] == CHAR_NULL)) {', '  if ((StrOffset == 0) && ((InputString[*Index + StrOffset] == CHAR_NULL) || !ReturnFlag)) {')
        text = replace(text, '  PrintStringAtWithWidth (Col + Length, Row, L"", Width - Length);', '  if (Length < Width) {\n    PrintStringAtWithWidth (Col + Length, Row, L"", Width - Length);\n  }')
    elif relative == DE + 'InputHandler.c':
        text = replace(text, '#include "FormDisplay.h"', '#include "FormDisplay.h"\n#include "ZedkSetupText.h"')
        text = function(text, 'ReadString', (REPO / 'patches/setup-read-string.c').read_text(encoding='utf-8'))
        text = replace(text, '  CHAR16                         *TempStringPtr;\n', '  CHAR16                         *TempStringPtr;\n  UINTN                          Index3;\n')
        text = replace(text, 'if (StrLen (StringPtr) > PopUpWidth) {\n      PopUpWidth = StrLen (StringPtr);', 'if (ZedkTextColumns (StringPtr, MAX_UINTN) > PopUpWidth) {\n      PopUpWidth = ZedkTextColumns (StringPtr, MAX_UINTN);')
        old = '''      if (StrLen (StringPtr) > (PopUpWidth - 1)) {
        TempStringPtr = AllocateZeroPool (sizeof (CHAR16) * (PopUpWidth - 1));
        ASSERT (TempStringPtr != NULL);
        CopyMem (TempStringPtr, StringPtr, (sizeof (CHAR16) * (PopUpWidth - 5)));
        FreePool (StringPtr);
        StringPtr = TempStringPtr;
        StrCatS (StringPtr, PopUpWidth - 1, L"...");
      }'''
        new = '''      if ((PopUpWidth > 5) && (ZedkTextColumns (StringPtr, MAX_UINTN) > (PopUpWidth - 1))) {
        TempStringPtr = AllocateZeroPool (sizeof (CHAR16) * (StrLen (StringPtr) + 4));
        ASSERT (TempStringPtr != NULL);
        Index3 = ZedkTextPrefix (StringPtr, PopUpWidth - 5);
        CopyMem (TempStringPtr, StringPtr, Index3 * sizeof (CHAR16));
        StrCatS (TempStringPtr, StrLen (StringPtr) + 4, L"...");
        FreePool (StringPtr);
        StringPtr = TempStringPtr;
      }'''
        text = replace(text, old, new)
    elif relative == DE + 'Popup.c':
        text = replace(text, '#include "FormDisplay.h"', '#include "FormDisplay.h"\n#include "ZedkSetupText.h"')
        text = function(text, 'GetStringOffsetWithWidth', '''VOID
GetStringOffsetWithWidth (
  IN CHAR16 *String,
  IN UINTN MaxWidth,
  OUT UINTN *Offset
  )
{
  *Offset = ZedkTextPrefix (String, MaxWidth);
}''')
        text = popup_ellipsis(text)
    elif relative == DE + 'FormDisplay.h':
        for name in ('gOkOption', 'gCancelOption', 'gYesOption', 'gNoOption'):
            text = text.replace('StrLen (' + name + ')', '(GetStringWidth (' + name + ') / sizeof (CHAR16) - 1)')
    elif relative == CD + 'CustomizedDisplayLibInternal.c':
        text = replace(text, '#include "CustomizedDisplayLibInternal.h"', '#include "CustomizedDisplayLibInternal.h"\n#include "ZedkSetupText.h"')
        text = replace(text, 'Index++, Count = Count + IncrementValue', 'Count = Count + ZedkCharColumns (String[Index], IncrementValue), Index++')
        text = function(text, 'PrintInternal', (REPO / 'patches/setup-print-internal.c').read_text(encoding='utf-8'))
        text = replace(text, '  UINTN                  ColumnIndex;\n', '  UINTN                  ColumnIndex;\n  UINTN                  TruncateIndex;\n')
        text = replace(text, "    if (StrLen (HotKey->HelpString) > ColumnIndexWidth) {\n      BakChar                              = HotKey->HelpString[ColumnIndexWidth];\n      HotKey->HelpString[ColumnIndexWidth] = L'\\0';\n    }", "    TruncateIndex = ZedkTextPrefix (HotKey->HelpString, ColumnIndexWidth);\n    if (HotKey->HelpString[TruncateIndex] != L'\\0') {\n      BakChar = HotKey->HelpString[TruncateIndex];\n      HotKey->HelpString[TruncateIndex] = L'\\0';\n    }")
        text = replace(text, '      HotKey->HelpString[ColumnIndexWidth] = BakChar;', '      HotKey->HelpString[TruncateIndex] = BakChar;')
    return text


def localized(relative, text, catalog):
    text = structure(relative, text)
    if relative in catalog['uni']:
        text = translate_uni(text, catalog['uni'][relative])
    if relative in catalog['literals']:
        text = translate_literals(text, catalog['literals'][relative])
    return text


def checksum(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--edk2', type=Path, required=True)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    catalog = json.loads((REPO / 'i18n/native-setup.json').read_text(encoding='utf-8'))
    manifest = json.loads((REPO / 'patches/setup-baselines.json').read_text(encoding='utf-8'))
    changed = 0
    for relative, record in manifest['files'].items():
        path = args.edk2 / relative
        raw, text, encoding = read_source(path)
        newline = '\r\n' if '\r\n' in text else '\n'
        text = text.replace('\r\n', '\n')
        actual = checksum(text)
        if actual in record['localized']:
            continue
        if actual in record.get('legacy_localized', []):
            result = popup_ellipsis(text) if relative == DE + 'Popup.c' else translate_uni(text, catalog['uni'][relative])
        elif relative == DE + 'InputHandler.c' and actual in record.get('previous_localized', []):
            result = replace(text,
                             '  View = AllocateZeroPool ((ScreenSize + 1) * sizeof (CHAR16));',
                             '  View = AllocateZeroPool ((MAX (StrLen (StringPtr), MAX (Maximum, ScreenSize)) + 1) * sizeof (CHAR16));')
        elif actual in record['source']:
            result = localized(relative, text, catalog)
        else:
            raise ValueError(f'Pinned Setup source mismatch: {relative}: {actual}')
        if checksum(result) not in record['localized']:
            raise ValueError(f'Unexpected Setup localization output: {relative}')
        if args.check:
            raise ValueError(f'Setup source is not localized: {relative}')
        path.write_bytes(result.replace('\n', newline).encode(encoding))
        changed += 1
    for relative, source in manifest['headers'].items():
        path = args.edk2 / relative
        expected = (REPO / source).read_bytes()
        if path.exists() and path.read_bytes() == expected:
            continue
        if args.check:
            raise ValueError(f'Setup header missing or changed: {relative}')
        if path.exists():
            raise ValueError(f'Refusing to overwrite an unexpected Setup header: {relative}')
        path.write_bytes(expected)
        changed += 1
    print(f'Setup localization: {len(manifest["files"])} sources verified, {changed} files changed.')


if __name__ == '__main__':
    main()
