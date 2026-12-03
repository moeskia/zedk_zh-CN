#!/usr/bin/env python3
"""Apply the pinned Setup source localization, session and cell-width fixes."""
import argparse
import hashlib
import json
import re
from pathlib import Path

from localize_sources import read_pinned_source, read_source, quote_uni, translate_literals, translate_uni, uni_entries

REPO = Path(__file__).resolve().parents[1]
UI = 'MdeModulePkg/Application/UiApp/'
DE = 'MdeModulePkg/Universal/DisplayEngineDxe/'
CD = 'MdeModulePkg/Library/CustomizedDisplayLib/'
BMM = 'MdeModulePkg/Library/BootMaintenanceManagerUiLib/'
FE = 'MdeModulePkg/Library/FileExplorerLib/'
HELP_STRINGS = {
    BMM + 'BootMaintenanceManagerStrings.uni': {
        'STR_ZEDK_GOTO_MAIN_HELP': 'Return to the boot maintenance main page.',
        'STR_ZEDK_BOOT_DELETE_HELP': 'Delete selected firmware boot entries without deleting disk files; the system may no longer boot automatically.',
        'STR_ZEDK_BOOT_ORDER_HELP': 'Choose the order in which firmware tries boot entries; a wrong order may boot another device.',
        'STR_ZEDK_DRIVER_DELETE_HELP': 'Stop loading selected EFI drivers on later boots; dependent devices may become unavailable.',
        'STR_ZEDK_DRIVER_ORDER_HELP': 'Change EFI driver load order for later boots; dependencies may require the existing order.',
        'STR_ZEDK_LOAD_DESC_HELP': 'Set the displayed name of this boot or driver entry; this does not rename the file.',
        'STR_ZEDK_OPTIONAL_DATA_HELP': 'Pass optional load data to the EFI program; leave empty unless its documentation requires it.',
        'STR_ZEDK_SAVE_HELP': 'Write pending changes on this page to firmware variables and return.',
        'STR_ZEDK_DISCARD_HELP': 'Discard pending changes on this page and return. Previously saved changes remain.',
        'STR_ZEDK_DRIVER_FILE_HELP': 'Choose a trusted EFI driver file to register for future boot; the file must match this platform.',
        'STR_ZEDK_FORCE_RECONNECT_HELP': 'Reconnect device controllers after this driver loads; enable only when the driver requires rebinding.',
        'STR_ZEDK_COM_DEVICE_HELP': 'Configure this serial port; use the same settings on the connected terminal.',
        'STR_ZEDK_BAUD_HELP': 'Set serial speed in bits per second; a mismatch causes garbled output or no communication.',
        'STR_ZEDK_DATA_BITS_HELP': 'Set serial data bits per character; this must match the connected terminal.',
        'STR_ZEDK_PARITY_HELP': 'Set serial error-checking parity; this must match the connected terminal.',
        'STR_ZEDK_STOP_BITS_HELP': 'Set serial stop bits between characters; this must match the connected terminal.',
        'STR_ZEDK_TERMINAL_HELP': 'Set serial terminal escape-sequence and character encoding conventions; a mismatch can corrupt the display.',
        'STR_ZEDK_FLOW_HELP': 'Use hardware flow control only with a cable and terminal supporting its handshake signals.',
    },
    FE + 'FileExplorerString.uni': {
        'STR_ZEDK_CREATE_FILE_HELP': 'Create the named file on the selected filesystem and return.',
        'STR_ZEDK_CREATE_FOLDER_HELP': 'Create the named directory on the selected filesystem and return.',
        'STR_ZEDK_CANCEL_CREATE_HELP': 'Return without creating a file or directory.',
        'STR_ZEDK_BROWSE_HELP': 'Open this filesystem or directory to choose a file; browsing does not modify it.',
        'STR_ZEDK_SELECT_FILE_HELP': 'Select this file for the operation shown in the calling page; confirm its path before proceeding.',
    },
}
POPUP_ELLIPSIS_BEFORE = '''      GetStringOffsetWithWidth (OutputString, gMaxRowWidth, &Length);
      TempString = AllocateZeroPool ((Length + 1) * sizeof (CHAR16));'''
POPUP_ELLIPSIS_AFTER = '''      GetStringOffsetWithWidth (OutputString, gMaxRowWidth > 3 ? gMaxRowWidth - 3 : 0, &Length);
      TempString = AllocateZeroPool ((Length + 4) * sizeof (CHAR16));'''


def replace(text, old, new, count=1):
    if text.count(old) != count:
        raise ValueError(f'Expected {count} source anchors: {old[:100]!r}')
    return text.replace(old, new)


def substitute(text, pattern, replacement, count):
    text, matches = re.subn(pattern, replacement, text)
    if matches != count:
        raise ValueError(f'Expected {count} source anchors: {pattern[:100]!r}; found {matches}')
    return text


def setup_help_hook(text):
    text = replace(text, '#include "ZedkSetupText.h"', '#include "ZedkSetupText.h"\n#include "ZedkSetupHelp.h"')
    return replace(text, '          RowCount      = BottomRow - TopRow + 1;',
                   '          if (!IsListEmpty (&gMenuOption) && (MenuOption != NULL) && (MenuOption->ThisTag != NULL)) {\n'
                   '            StringPtr = ZedkOptionHelp (&gFormData->FormSetGuid, MenuOption->ThisTag->OpCode, StringPtr);\n'
                   '            StringPtr = ZedkFallbackHelp (MenuOption->ThisTag->OpCode, MenuOption->Description, (BOOLEAN)(MenuOption->ReadOnly || MenuOption->GrayOut), StringPtr);\n'
                   '          }\n\n          RowCount      = BottomRow - TopRow + 1;')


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


def help_strings(relative, text):
    for token, message in HELP_STRINGS.get(relative, {}).items():
        if re.search(r'^#string\s+' + token + r'\b', text, re.M) is None:
            text += '\n#string ' + token + ' #language en-US ' + json.dumps(message) + '\n'
    return text


def refresh_uni(relative, text, translations):
    text = help_strings(relative, text)
    for token, _, start, end in reversed(list(uni_entries(text))):
        block = text[start:end]
        block = re.sub(r'#language\s+zh-CN\s+"(?:\\.|[^"\\])*"',
                       lambda _: '#language zh-CN ' + quote_uni(translations[token]), block)
        text = text[:start] + block + text[end:]
    return translate_uni(text, translations)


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
    elif relative == BMM + 'BootMaintenanceManager.vfr':
        for token, help_token, count in (
            ('STR_FORM_GOTO_MAIN', 'STR_ZEDK_GOTO_MAIN_HELP', 4),
            ('STR_LOAD_OPTION_DESC', 'STR_ZEDK_LOAD_DESC_HELP', 2),
            ('STR_OPTIONAL_DATA', 'STR_ZEDK_OPTIONAL_DATA_HELP', 2),
            ('STR_LOAD_OPTION_FORCE_RECON', 'STR_ZEDK_FORCE_RECONNECT_HELP', 1),
            ('STR_FORM_DRV_ADD_FILE_TITLE', 'STR_ZEDK_DRIVER_FILE_HELP', 1),
            ('STR_FORM_BOOT_DEL_TITLE', 'STR_ZEDK_BOOT_DELETE_HELP', 1),
            ('STR_FORM_BOOT_CHG_TITLE', 'STR_ZEDK_BOOT_ORDER_HELP', 1),
            ('STR_FORM_DRV_DEL_TITLE', 'STR_ZEDK_DRIVER_DELETE_HELP', 1),
            ('STR_FORM_DRV_CHG_TITLE', 'STR_ZEDK_DRIVER_ORDER_HELP', 1),
        ):
            text = substitute(text, r'(prompt\s*=\s*STRING_TOKEN\(' + token + r'\),\s*help\s*=\s*)STRING_TOKEN\(\w+\)',
                              r'\1STRING_TOKEN(' + help_token + ')', count)
        text = replace(text, 'help   = STRING_TOKEN(STR_SAVE_AND_EXIT),', 'help   = STRING_TOKEN(STR_ZEDK_SAVE_HELP),', 2)
        text = replace(text, 'help   = STRING_TOKEN(STR_NO_SAVE_AND_EXIT),', 'help   = STRING_TOKEN(STR_ZEDK_DISCARD_HELP),', 2)
    elif relative == BMM + 'UpdatePage.c':
        text = replace(text, 'STRING_TOKEN (STR_FORM_GOTO_MAIN),\n      STRING_TOKEN (STR_FORM_GOTO_MAIN),', 'STRING_TOKEN (STR_FORM_GOTO_MAIN),\n      STRING_TOKEN (STR_ZEDK_GOTO_MAIN_HELP),')
        text = replace(text, 'STRING_TOKEN (STR_CHANGE_ORDER),             // Question prompt text\n      STRING_TOKEN (STR_CHANGE_ORDER),             // Question help text',
                            'STRING_TOKEN (STR_CHANGE_ORDER),             // Question prompt text\n      STRING_TOKEN (QuestionId == BOOT_OPTION_ORDER_QUESTION_ID ? STR_ZEDK_BOOT_ORDER_HELP : STR_ZEDK_DRIVER_ORDER_HELP), // Question help text')
        text = replace(text, 'STRING_TOKEN (STR_COM_BAUD_RATE),\n    STRING_TOKEN (STR_COM_BAUD_RATE),', 'STRING_TOKEN (STR_COM_BAUD_RATE),\n    STRING_TOKEN (STR_ZEDK_BAUD_HELP),')
        text = replace(text, 'STRING_TOKEN (STR_COM_DATA_BITS),\n    STRING_TOKEN (STR_COM_DATA_BITS),', 'STRING_TOKEN (STR_COM_DATA_BITS),\n    STRING_TOKEN (STR_ZEDK_DATA_BITS_HELP),')
        text = replace(text, 'STRING_TOKEN (STR_COM_PARITY),\n    STRING_TOKEN (STR_COM_PARITY),', 'STRING_TOKEN (STR_COM_PARITY),\n    STRING_TOKEN (STR_ZEDK_PARITY_HELP),')
        text = replace(text, 'STRING_TOKEN (STR_COM_STOP_BITS),\n    STRING_TOKEN (STR_COM_STOP_BITS),', 'STRING_TOKEN (STR_COM_STOP_BITS),\n    STRING_TOKEN (STR_ZEDK_STOP_BITS_HELP),')
        text = replace(text, 'STRING_TOKEN (STR_COM_TERMI_TYPE),\n    STRING_TOKEN (STR_COM_TERMI_TYPE),', 'STRING_TOKEN (STR_COM_TERMI_TYPE),\n    STRING_TOKEN (STR_ZEDK_TERMINAL_HELP),')
        text = replace(text, 'STRING_TOKEN (STR_COM_FLOW_CONTROL),\n    STRING_TOKEN (STR_COM_FLOW_CONTROL),', 'STRING_TOKEN (STR_COM_FLOW_CONTROL),\n    STRING_TOKEN (STR_ZEDK_FLOW_HELP),')
        text = replace(text, 'NewMenuEntry->DisplayStringToken,\n      STRING_TOKEN (STR_NULL_STRING),\n      EFI_IFR_FLAG_CALLBACK,\n      (UINT16)(TERMINAL_OPTION_OFFSET + Index)', 'NewMenuEntry->DisplayStringToken,\n      STRING_TOKEN (STR_ZEDK_COM_DEVICE_HELP),\n      EFI_IFR_FLAG_CALLBACK,\n      (UINT16)(TERMINAL_OPTION_OFFSET + Index)')
        start = text.index('UpdateBootDelPage (')
        body_start = text.index('HiiCreateCheckBoxOpCode (', start)
        body_end = text.index(');', body_start)
        fragment = text[body_start:body_end]
        text = text[:body_start] + replace(fragment, 'NewMenuEntry->HelpStringToken', 'STRING_TOKEN (STR_ZEDK_BOOT_DELETE_HELP)') + text[body_end:]
        start = text.index('UpdateDrvDelPage (')
        body_start = text.index('HiiCreateCheckBoxOpCode (', start)
        body_end = text.index(');', body_start)
        fragment = text[body_start:body_end]
        text = text[:body_start] + replace(fragment, 'NewMenuEntry->HelpStringToken', 'STRING_TOKEN (STR_ZEDK_DRIVER_DELETE_HELP)') + text[body_end:]
        text = replace(text, 'STRING_TOKEN (STR_SAVE_AND_EXIT),\n      STRING_TOKEN (STR_NULL_STRING),', 'STRING_TOKEN (STR_SAVE_AND_EXIT),\n      STRING_TOKEN (STR_ZEDK_SAVE_HELP),')
        text = replace(text, 'STRING_TOKEN (STR_NO_SAVE_AND_EXIT),\n    STRING_TOKEN (STR_NULL_STRING),', 'STRING_TOKEN (STR_NO_SAVE_AND_EXIT),\n    STRING_TOKEN (STR_ZEDK_DISCARD_HELP),')
        text = replace(text, 'NewMenuEntry->DisplayStringToken,\n      STRING_TOKEN (STR_NULL_STRING),\n      EFI_IFR_FLAG_CALLBACK,\n      (UINT16)(HANDLE_OPTION_OFFSET + Index)', 'NewMenuEntry->DisplayStringToken,\n      STRING_TOKEN (STR_ZEDK_DRIVER_FILE_HELP),\n      EFI_IFR_FLAG_CALLBACK,\n      (UINT16)(HANDLE_OPTION_OFFSET + Index)')
        text = replace(text, 'STRING_TOKEN (STR_LOAD_OPTION_DESC),\n    STRING_TOKEN (STR_NULL_STRING),', 'STRING_TOKEN (STR_LOAD_OPTION_DESC),\n    STRING_TOKEN (STR_ZEDK_LOAD_DESC_HELP),')
        text = replace(text, 'STRING_TOKEN (STR_OPTIONAL_DATA),\n    STRING_TOKEN (STR_NULL_STRING),', 'STRING_TOKEN (STR_OPTIONAL_DATA),\n    STRING_TOKEN (STR_ZEDK_OPTIONAL_DATA_HELP),')
        text = replace(text, 'STRING_TOKEN (STR_LOAD_OPTION_FORCE_RECON),\n    STRING_TOKEN (STR_LOAD_OPTION_FORCE_RECON),', 'STRING_TOKEN (STR_LOAD_OPTION_FORCE_RECON),\n    STRING_TOKEN (STR_ZEDK_FORCE_RECONNECT_HELP),')
    elif relative == FE + 'FileExplorerVfr.vfr':
        text = replace(text, 'help   = STRING_TOKEN(STR_CREATE_FILE_AND_EXIT),', 'help   = STRING_TOKEN(STR_ZEDK_CREATE_FILE_HELP),')
        text = replace(text, 'help   = STRING_TOKEN(STR_NO_CREATE_FILE_AND_EXIT),', 'help   = STRING_TOKEN(STR_ZEDK_CANCEL_CREATE_HELP),')
        text = replace(text, 'help   = STRING_TOKEN(STR_CREATE_FOLDER_AND_EXIT),', 'help   = STRING_TOKEN(STR_ZEDK_CREATE_FOLDER_HELP),')
        text = replace(text, 'help   = STRING_TOKEN(STR_NO_CREATE_FOLDER_AND_EXIT),', 'help   = STRING_TOKEN(STR_ZEDK_CANCEL_CREATE_HELP),')
    elif relative == FE + 'FileExplorer.c':
        text = replace(text, 'NewMenuEntry->DisplayStringToken,\n        STRING_TOKEN (STR_NULL_STRING),\n        EFI_IFR_FLAG_CALLBACK,\n        0', 'NewMenuEntry->DisplayStringToken,\n        STRING_TOKEN (STR_ZEDK_SELECT_FILE_HELP),\n        EFI_IFR_FLAG_CALLBACK,\n        0')
        text = replace(text, 'NewMenuEntry->DisplayStringToken,\n        STRING_TOKEN (STR_NULL_STRING),\n        EFI_IFR_FLAG_CALLBACK,\n        (UINT16)(FILE_OPTION_OFFSET + Index + mQuestionIdUpdate)', 'NewMenuEntry->DisplayStringToken,\n        STRING_TOKEN (STR_ZEDK_BROWSE_HELP),\n        EFI_IFR_FLAG_CALLBACK,\n        (UINT16)(FILE_OPTION_OFFSET + Index + mQuestionIdUpdate)')
    elif relative == DE + 'FormDisplay.c':
        text = replace(text, '#include "FormDisplay.h"', '#include "FormDisplay.h"\n#include "ZedkSetupText.h"')
        text = setup_help_hook(text)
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
        text = refresh_uni(relative, text, catalog['uni'][relative])
    if relative in catalog['literals']:
        text = translate_literals(text, catalog['literals'][relative])
    return text


def checksum(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def upgrade(relative, text, catalog, root, manifest, record):
    if relative in catalog['uni']:
        return refresh_uni(relative, text, catalog['uni'][relative])
    if relative == DE + 'Popup.c':
        return popup_ellipsis(text)
    if relative == DE + 'InputHandler.c':
        return replace(text, 'ScreenSize + 1', 'MAX (StrLen (StringPtr), MAX (Maximum, ScreenSize)) + 1')
    if relative == DE + 'FormDisplay.c':
        return setup_help_hook(text)
    if relative == FE + 'FileExplorer.c':
        return structure(relative, text)
    for revision in manifest['revisions']:
        try:
            _, candidate, _ = read_pinned_source(root, revision, relative)
        except Exception:
            continue
        candidate = candidate.replace('\r\n', '\n')
        if checksum(candidate) in record['source']:
            return localized(relative, candidate, catalog)
    raise ValueError(f'Pinned Setup baseline unavailable: {relative}')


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
        if actual not in record['source'] and actual not in record['localized'] and actual not in record.get('legacy_localized', []) and actual not in record.get('previous_localized', []):
            raise ValueError(f'Pinned Setup source mismatch: {relative}: {actual}')
        if actual in record['source']:
            result = localized(relative, text, catalog)
        else:
            result = upgrade(relative, text, catalog, args.edk2, manifest, record)
        if checksum(result) not in record['localized']:
            raise ValueError(f'Unexpected Setup localization output: {relative}')
        if checksum(result) == actual:
            continue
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
    from setup_help import render_header
    help_data = args.edk2 / DE / 'ZedkSetupHelpData.h'
    expected = render_header(REPO / 'i18n/oem/contextual-help.json', REPO / 'i18n/native-context-help.json').encode('ascii')
    if not help_data.exists() or help_data.read_bytes() != expected:
        if args.check:
            raise ValueError(f'Setup help data missing or changed: {help_data}')
        help_data.parent.mkdir(parents=True, exist_ok=True)
        help_data.write_bytes(expected)
        changed += 1
    print(f'Setup localization: {len(manifest["files"])} sources verified, {changed} files changed.')


if __name__ == '__main__':
    main()
