#!/usr/bin/env python3
"""Regenerate the small Shell-session and serial-column source patches."""
import difflib
from pathlib import Path
from localize_sources import read_pinned_source

REPO = Path(__file__).resolve().parents[1]
EDK = REPO / 'dependencies/edk2'
EDK_COMMIT = 'b7a715f7c03c45c6b4575bf88596bfd79658b8ce'


def edk_source(path):
    return read_pinned_source(EDK, EDK_COMMIT, path)[1]


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f'Pinned patch target changed: {old[:100]!r}')
    return text.replace(old, new, 1)


def write_patch(name, changes):
    output = ''
    for path, original, modified in changes:
        original = original.replace('\r\n', '\n')
        modified = modified.replace('\r\n', '\n')
        output += ''.join(difflib.unified_diff(original.splitlines(keepends=True), modified.splitlines(keepends=True), fromfile='a/' + path if original else '/dev/null', tofile='b/' + path))
    path = REPO / 'patches' / name
    path.parent.mkdir(exist_ok=True)
    path.write_bytes(output.encode('utf-8'))


def terminal_patch():
    path = 'MdeModulePkg/Universal/Console/TerminalDxe/TerminalConOut.c'
    original = edk_source(path)
    newline = '\r\n' if '\r\n' in original else '\n'
    text = original.replace('\r\n', '\n')
    helper = '''STATIC
UINTN
ZedkTerminalUnicodeWidth (
  IN CHAR16 Character
  )
{
  if (((Character >= 0x1100) && (Character <= 0x115F)) ||
      ((Character >= 0x2329) && (Character <= 0x232A)) ||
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

'''
    text = replace_once(text, 'CHAR16  mSetModeString[]', helper + 'CHAR16  mSetModeString[]')
    text = replace_once(text, '  CHAR8                        CrLfStr[2];', '  CHAR8                        CrLfStr[2];\n  CHAR8                        Padding;\n  UINTN                        GlyphWidth;\n  UINTN                        CharacterWidth;\n  UINTN                        WidthIndex;')
    text = replace_once(text, '  AsciiChar  = 0;', '  AsciiChar  = 0;\n  GlyphWidth = 1;')
    text = replace_once(text, '''    //
    // Skip WIDE_CHAR/NARROW_CHAR, because they are not displayable.
    //
    if ((*WString == WIDE_CHAR) || (*WString == NARROW_CHAR)) {
      continue;
    }

    switch (TerminalDevice->TerminalType) {''', '''    if (*WString == WIDE_CHAR) {
      GlyphWidth = 2;
      continue;
    }

    if (*WString == NARROW_CHAR) {
      GlyphWidth = 1;
      continue;
    }

    CharacterWidth = 1;
    if ((TerminalDevice->TerminalType == TerminalTypeVtUtf8) &&
        !TerminalDevice->OutputEscChar && (*WString >= 0x20))
    {
      CharacterWidth = MAX (GlyphWidth, ZedkTerminalUnicodeWidth (*WString));
      // Never send half of a wide glyph in the last terminal column.
      if (((UINTN)Mode->CursorColumn + CharacterWidth) > MaxColumn) {
        CrLfStr[0] = '\\r';
        CrLfStr[1] = '\\n';
        Length = sizeof (CrLfStr);
        Status = TerminalDevice->SerialIo->Write (TerminalDevice->SerialIo, &Length, CrLfStr);
        if (EFI_ERROR (Status)) {
          goto OutputError;
        }

        Mode->CursorColumn = 0;
        if (Mode->CursorRow < (INT32)(MaxRow - 1)) {
          Mode->CursorRow++;
        }
      }
    }

    switch (TerminalDevice->TerminalType) {''')
    text = replace_once(text, '''        if (EFI_ERROR (Status)) {
          goto OutputError;
        }

        break;
    }

    //
    //  Update cursor position.''', '''        if (EFI_ERROR (Status)) {
          goto OutputError;
        }

        if ((CharacterWidth == 2) && (ZedkTerminalUnicodeWidth (*WString) == 1)) {
          Padding = ' ';
          Length = 1;
          Status = TerminalDevice->SerialIo->Write (TerminalDevice->SerialIo, &Length, &Padding);
          if (EFI_ERROR (Status)) {
            goto OutputError;
          }
        }

        break;
    }

    //
    //  Update cursor position.''')
    old = '''      default:
        if (Mode->CursorColumn < (INT32)(MaxColumn - 1)) {
          Mode->CursorColumn++;
        } else {
          Mode->CursorColumn = 0;
          if (Mode->CursorRow < (INT32)(MaxRow - 1)) {
            Mode->CursorRow++;
          }

          if ((TerminalDevice->TerminalType == TerminalTypeTtyTerm) &&
              !TerminalDevice->OutputEscChar)
          {'''
    new = '''      default:
        for (WidthIndex = 0; WidthIndex < CharacterWidth; WidthIndex++) {
          if (Mode->CursorColumn < (INT32)(MaxColumn - 1)) {
            Mode->CursorColumn++;
          } else {
            Mode->CursorColumn = 0;
            if (Mode->CursorRow < (INT32)(MaxRow - 1)) {
              Mode->CursorRow++;
            }

            if (((TerminalDevice->TerminalType == TerminalTypeTtyTerm) ||
                 (TerminalDevice->TerminalType == TerminalTypeVtUtf8)) &&
                !TerminalDevice->OutputEscChar)
            {'''
    text = replace_once(text, old, new)
    text = replace_once(text, '''          }
        }

        break;
    }
  }

  if (Warning)''', '''            }
          }
        }

        break;
    }
  }

  if (Warning)''')
    write_patch('terminal-utf8-width.patch', [(path, original, text.replace('\n', newline))])


def shell_patch():
    changes = []
    path = 'ShellPkg/Application/Shell/Shell.c'
    original = edk_source(path)
    newline = '\r\n' if '\r\n' in original else '\n'
    text = original.replace('\r\n', '\n')
    helper = '''#include <Protocol/ZedkSession.h>

STATIC
VOID
ZedkCheckSessionExit (
  VOID
  )
{
  ZEDK_SESSION_PROTOCOL *Session;
  EFI_STATUS Status;

  Status = gBS->LocateProtocol (&gZedkSessionProtocolGuid, NULL, (VOID **)&Session);
  if (!EFI_ERROR (Status) && (Session->Revision == ZEDK_SESSION_REVISION) &&
      Session->Active && (Session->Action != ZedkSessionShell) &&
      !ShellCommandGetExit ())
  {
    ShellCommandRegisterExit (FALSE, 0);
  }
}
'''
    text = replace_once(text, '#include "Shell.h"', '#include "Shell.h"\n' + helper)
    text = replace_once(text, '  SHELL_FREE_NON_NULL (CommandWithPath);\n\n  return (Status);', '  SHELL_FREE_NON_NULL (CommandWithPath);\n  ZedkCheckSessionExit ();\n\n  return (Status);')
    changes.append((path, original, text.replace('\n', newline)))
    path = 'ShellPkg/Application/Shell/Shell.inf'
    original = edk_source(path)
    newline = '\r\n' if '\r\n' in original else '\n'
    text = original.replace('\r\n', '\n')
    text = replace_once(text, '[Packages]\n', '[Packages]\n  Zedk/Zedk.dec\n')
    text = replace_once(text, '[Protocols]\n', '[Protocols]\n  gZedkSessionProtocolGuid                               ## SOMETIMES_CONSUMES\n')
    changes.append((path, original, text.replace('\n', newline)))
    write_patch('shell-session.patch', changes)


if __name__ == '__main__':
    terminal_patch()
    shell_patch()
