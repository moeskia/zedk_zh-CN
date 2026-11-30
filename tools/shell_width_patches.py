#!/usr/bin/env python3
"""Generate column-aware Shell history and editor patches from pinned sources."""
import json

from localize_sources import translate_literals
from shell_make_patches import EDK, REPO, edk_source, replace_once, write_patch

WIDTH_HEADER = '''#ifndef ZEDK_TEXT_WIDTH_H_
#define ZEDK_TEXT_WIDTH_H_

STATIC inline UINTN
ZedkTextCharWidth (CHAR16 Character)
{
  if ((Character == 0xFFF0) || (Character == 0xFFF1)) {
    return 0;
  }
  if (((Character >= 0x1100) && (Character <= 0x115F)) ||
      ((Character >= 0x2329) && (Character <= 0x232A)) ||
      ((Character >= 0x2E80) && (Character <= 0xA4CF) && (Character != 0x303F)) ||
      ((Character >= 0xAC00) && (Character <= 0xD7A3)) ||
      ((Character >= 0xF900) && (Character <= 0xFAFF)) ||
      ((Character >= 0xFE10) && (Character <= 0xFE19)) ||
      ((Character >= 0xFE30) && (Character <= 0xFE6F)) ||
      ((Character >= 0xFF00) && (Character <= 0xFF60)) ||
      ((Character >= 0xFFE0) && (Character <= 0xFFE6))) {
    return 2;
  }
  return 1;
}

STATIC inline UINTN
ZedkTextWidth (CONST CHAR16 *Text, UINTN Count)
{
  UINTN Width;
  Width = 0;
  while ((Count-- != 0) && (*Text != 0)) {
    Width += ZedkTextCharWidth (*Text++);
  }
  return Width;
}

STATIC inline VOID
ZedkTextAdvance (CONST CHAR16 *Text, UINTN Count, UINTN Columns, UINTN *Column, UINTN *Row)
{
  UINTN Width;
  while ((Count-- != 0) && (*Text != 0)) {
    Width = ZedkTextCharWidth (*Text++);
    if (*Column + Width > Columns) {
      *Column = 0;
      (*Row)++;
    }
    *Column += Width;
    if (*Column >= Columns) {
      *Column = 0;
      (*Row)++;
    }
  }
}

STATIC inline UINTN
ZedkTextFit (CONST CHAR16 *Text, UINTN Count, UINTN Columns, UINTN Rows, UINTN Column, UINTN Row)
{
  UINTN Index;
  UINTN NextColumn;
  UINTN NextRow;
  for (Index = 0; (Index < Count) && (Text[Index] != 0); Index++) {
    NextColumn = Column;
    NextRow = Row;
    ZedkTextAdvance (Text + Index, 1, Columns, &NextColumn, &NextRow);
    if (NextRow >= Rows) {
      break;
    }
    Column = NextColumn;
    Row = NextRow;
  }
  return Index;
}
#endif
'''


def localized(path):
    original = edk_source(path).replace('\r\n', '\n')
    data = json.loads((REPO / 'i18n/native-shell.json').read_text(encoding='utf-8'))
    return translate_literals(original, data.get('literals', {}).get(path, {}))


def logger_changes():
    path = 'ShellPkg/Application/Shell/ConsoleLogger.c'
    original = localized(path)
    text = replace_once(original, '#include "Shell.h"', '#include "Shell.h"\n#include <Library/ZedkTextWidth.h>')
    text = replace_once(text, '  UINTN         PrintIndex;', '  UINTN         PrintIndex;\n  UINTN         CharacterWidth;')
    begin = text.index('      default:', text.index('AppendStringToHistory ('))
    end = text.index('    } // switch for character', begin)
    replacement = '''      default:
        CharacterWidth = ZedkTextCharWidth (*Walker);
        if (CharacterWidth == 0) {
          break;
        }
        if ((UINTN)ConsoleInfo->HistoryMode.CursorColumn + CharacterWidth > ConsoleInfo->ColsPerScreen) {
          AppendStringToHistory (L"\\r\\n", ConsoleInfo);
        }
        PrintIndex = ConsoleInfo->HistoryMode.CursorRow * ConsoleInfo->ColsPerScreen + ConsoleInfo->HistoryMode.CursorColumn;
        ConsoleInfo->Buffer[PrintIndex + 2 * ConsoleInfo->HistoryMode.CursorRow] = *Walker;
        ConsoleInfo->Attributes[PrintIndex] = ConsoleInfo->HistoryMode.Attribute;
        if (CharacterWidth == 2) {
          // A zero-width continuation occupies the second physical history cell.
          ConsoleInfo->Buffer[PrintIndex + 1 + 2 * ConsoleInfo->HistoryMode.CursorRow] = 0xFFF0;
          ConsoleInfo->Attributes[PrintIndex + 1] = ConsoleInfo->HistoryMode.Attribute;
        }
        ConsoleInfo->HistoryMode.CursorColumn += (INT32)CharacterWidth;
        if ((UINTN)ConsoleInfo->HistoryMode.CursorColumn >= ConsoleInfo->ColsPerScreen) {
          AppendStringToHistory (L"\\r\\n", ConsoleInfo);
        }
        break;
'''
    text = text[:begin] + replacement + text[end:]
    begin = text.index('ConsoleLoggerPrintWithPageBreak (')
    end = text.index('\n/**', begin)
    part = text[begin:end]
    part = replace_once(part, '  CHAR16        TempChar;', '  CHAR16        TempChar;\n  UINTN         Column;')
    part = replace_once(part, '  StringCopy = NULL;', '  Column = ConsoleInfo->OurConOut.Mode->CursorColumn;\n  StringCopy = NULL;')
    part = part.replace('ConsoleInfo->OurConOut.Mode->CursorColumn', 'Column')
    part = part.replace('  Column = Column;', '  Column = ConsoleInfo->OurConOut.Mode->CursorColumn;')
    part = part.replace('        ConsoleInfo->OurConOut.Mode->CursorRow++;\n', '')
    part = replace_once(part, '        Column++;', '        Column += ZedkTextCharWidth (*Walker);')
    part = replace_once(part, 'if ((INTN)ConsoleInfo->ColsPerScreen == Column + 1)', 'if ((UINTN)ConsoleInfo->ColsPerScreen <= Column)')
    part = replace_once(part, '        Column = 0;\n        } // last column', '        Column = ConsoleInfo->OurConOut.Mode->CursorColumn;\n        } // last column')
    part = part.replace('if ((ConsoleInfo->RowsPerScreen) -1 == ShellInfoObject.ConsoleInfo->RowCounter)', 'if ((ConsoleInfo->RowsPerScreen) - 1 <= ShellInfoObject.ConsoleInfo->RowCounter)')
    text = text[:begin] + part + text[end:]
    return path, original, text


def input_bar_changes():
    path = 'ShellPkg/Library/UefiShellDebug1CommandsLib/EditInputBar.c'
    original = localized(path)
    text = replace_once(original, '#include "EditInputBar.h"', '#include "EditInputBar.h"\n#include <Library/ZedkTextWidth.h>')
    text = replace_once(text, '  mPromptLen = StrLen (mPrompt);', '  mPromptLen = ZedkTextWidth (mPrompt, MAX_UINTN);')
    text = replace_once(text, '  if (StrStr (mPrompt, L"Yes/No")) {', '  if (StringSize == 1) {')
    text = replace_once(text, '  Limit      = LastColumn - mPromptLen - 1;', '  Limit = LastColumn > mPromptLen + 1 ? LastColumn - mPromptLen - 1 : 0;')
    begin = text.index('  if (Size <= Limit)')
    end = text.index('\n  gST->ConOut->EnableCursor', begin)
    text = text[:begin] + '''  Buffer = mReturnString;
  while ((*Buffer != 0) && (ZedkTextWidth (Buffer, MAX_UINTN) > Limit)) {
    Buffer++;
  }
''' + text[end:]
    text = replace_once(text, '  Size = StrLen (Buffer);', '  Size = ZedkTextWidth (Buffer, MAX_UINTN);')
    text = replace_once(text, 'ShellPrintEx ((INT32)(mPromptLen + Size), ((INT32)LastRow) - 1, L" ");', 'ShellPrintEx ((INT32)(mPromptLen + Index), ((INT32)LastRow) - 1, L" ");')
    return path, original, text


def editor_changes():
    path = 'ShellPkg/Library/UefiShellDebug1CommandsLib/Edit/FileBuffer.c'
    original = localized(path)
    text = replace_once(original, '#include "TextEditor.h"', '#include "TextEditor.h"\n#include <Library/ZedkTextWidth.h>')
    text = replace_once(text, '  UINTN   BufLen;', '  UINTN   BufLen;\n  UINTN   Cells;\n  UINTN   Count;\n  UINTN   Index;\n  UINTN   Width;')
    begin = text.index('    StrnCpyS (PrintLine,')
    end = text.index('\n    PrintLine2 =', begin)
    text = text[:begin] + '''    Cells = 0;
    Count = 0;
    for (Index = 0; (Index < Limit) && (Buffer[Index] != 0); Index++) {
      Width = ZedkTextCharWidth (Buffer[Index]);
      if (Width == 0) {
        continue;
      }
      if (Cells + Width > MainEditor.ScreenSize.Column) {
        break;
      }
      PrintLine[Count] = Buffer[Index];
      Count++;
      Cells += Width;
    }
    PadLength = MainEditor.ScreenSize.Column - Cells;
    SetMem16 (PrintLine + Count, PadLength * sizeof (CHAR16), L' ');
    PrintLine[Count + PadLength] = CHAR_NULL;
''' + text[end:]
    begin = text.index('  Right = RightCurrentScreen (NewFilePosCol);')
    end = text.index('\n}\n', begin)
    text = text[:begin] + '''  FileBuffer.CurrentLine = MoveCurrentLine (RowGap);
  FileBuffer.FilePosition.Column = NewFilePosCol;
  if (FileBuffer.LowVisibleRange.Column > NewFilePosCol) {
    FileBuffer.LowVisibleRange.Column = NewFilePosCol;
  }
  while (ZedkTextWidth (FileBuffer.CurrentLine->Buffer + FileBuffer.LowVisibleRange.Column - 1,
                        NewFilePosCol - FileBuffer.LowVisibleRange.Column) >= MainEditor.ScreenSize.Column) {
    FileBuffer.LowVisibleRange.Column++;
  }
  FileBuffer.DisplayPosition.Column = 1 + ZedkTextWidth (
    FileBuffer.CurrentLine->Buffer + FileBuffer.LowVisibleRange.Column - 1,
    NewFilePosCol - FileBuffer.LowVisibleRange.Column);
''' + text[end:]
    text = text.replace('  INTN     ColGap;\n', '').replace('  BOOLEAN  Right;\n', '').replace('  BOOLEAN  Left;\n', '')
    text = text.replace('  ColGap = NewFilePosCol - FileBuffer.FilePosition.Column;\n', '')
    return path, original, text


def stdin_width_changes():
    path = 'ShellPkg/Application/Shell/FileHandleWrappers.c'
    original = localized(path)
    text = replace_once(original, '#include "Shell.h"', '#include "Shell.h"\n#include <Library/ZedkTextWidth.h>')
    text = replace_once(text, '  UINTN          SkipLength;', '''  UINTN          StartRow;
  UINTN          OldTailRow;
  UINTN          OldTailColumn;
  UINTN          NewTailRow;
  UINTN          NewTailColumn;
  UINTN          CursorRow;
  UINTN          CursorColumn;
  UINTN          ClearCells;
  UINTN          TailIndex;''')
    text = replace_once(text, '  Row    = gST->ConOut->Mode->CursorRow;', '  Row = StartRow = gST->ConOut->Mode->CursorRow;')
    text = replace_once(text, '  do {\n    //\n    // Read a key', '''  do {
    OldTailColumn = StartColumn;
    OldTailRow    = StartRow;
    ZedkTextAdvance (CurrentString, StringLen, TotalColumn, &OldTailColumn, &OldTailRow);
    //
    // Read a key''')
    text = replace_once(text, '''        TailRow    = Row + (StringLen - StringCurPos + Column) / TotalColumn;
        TailColumn = (StringLen - StringCurPos + Column) % TotalColumn;''', '''        TailRow    = StartRow;
        TailColumn = StartColumn;
        ZedkTextAdvance (CurrentString, StringLen, TotalColumn, &TailColumn, &TailRow);''')
    text = text.replace('          MoveCursorBackward (TotalColumn, &Column, &Row);', '')
    text = text.replace('              MoveCursorBackward (TotalColumn, &Column, &Row);', '')
    text = text.replace('              MoveCursorForward (TotalColumn, TotalRow, &Column, &Row);', '')
    text = replace_once(text, '''          CurrentString[StringCurPos] = Key.UnicodeChar;''', '''          CursorColumn = StartColumn;
          CursorRow    = 0;
          ZedkTextAdvance (CurrentString, StringCurPos, TotalColumn, &CursorColumn, &CursorRow);
          ZedkTextAdvance (&Key.UnicodeChar, 1, TotalColumn, &CursorColumn, &CursorRow);
          TailIndex = StringCurPos;
          if (!ShellInfoObject.ViewingSettings.InsertMode && (TailIndex < StringLen)) {
            TailIndex++;
          }
          ZedkTextAdvance (CurrentString + TailIndex, StringLen - TailIndex, TotalColumn, &CursorColumn, &CursorRow);
          if (CursorRow >= TotalRow - 1) {
            break;
          }

          CurrentString[StringCurPos] = Key.UnicodeChar;''')
    # Check capacity before moving an insertion suffix.
    insertion = '''          if (ShellInfoObject.ViewingSettings.InsertMode) {
            CopyMem (CurrentString + StringCurPos + 1, CurrentString + StringCurPos, (StringLen - StringCurPos)*sizeof (CurrentString[0]));
          }

'''
    text = replace_once(text, insertion, '')
    text = replace_once(text, '          CurrentString[StringCurPos] = Key.UnicodeChar;', insertion + '          CurrentString[StringCurPos] = Key.UnicodeChar;')
    text = replace_once(text, '            if (StringLen != 0) {', '            if (StringCurPos < StringLen) {')
    text = replace_once(text, '''            Row         -= (StringCurPos + StartColumn) / TotalColumn;
            Column       = StartColumn;
            StringCurPos = 0;''', '            StringCurPos = 0;')
    text = replace_once(text, '''            TailRow      = Row + (StringLen - StringCurPos + Column) / TotalColumn;
            TailColumn   = (StringLen - StringCurPos + Column) % TotalColumn;
            Row          = TailRow;
            Column       = TailColumn;
            StringCurPos = StringLen;''', '            StringCurPos = StringLen;')
    text = replace_once(text, '''            Row             -= (StringCurPos + StartColumn) / TotalColumn;
            Column           = StartColumn;''', '            StringCurPos     = 0;')
    text = replace_once(text, '''      Column       = (StartColumn + TabUpdatePos) % TotalColumn;
      Row         -= (StartColumn + StringCurPos) / TotalColumn - (StartColumn + TabUpdatePos) / TotalColumn;''', '')
    text = replace_once(text, '      OutputLength = StrLen (TabOutputStr) < MaxStr - 1 ? StrLen (TabOutputStr) : MaxStr - 1;', '''      CursorColumn = StartColumn;
      CursorRow    = 0;
      ZedkTextAdvance (CurrentString, TabUpdatePos, TotalColumn, &CursorColumn, &CursorRow);
      OutputLength = ZedkTextFit (TabOutputStr, MaxStr - 1 - TabUpdatePos, TotalColumn, TotalRow - 1, CursorColumn, CursorRow);''')
    text = replace_once(text, '''      Column = StartColumn;
      Row   -= (StringCurPos + StartColumn) / TotalColumn;''', '')
    text = replace_once(text, '      OutputLength = StrLen (LinePos->Buffer) < MaxStr - 1 ? StrLen (LinePos->Buffer) : MaxStr - 1;', '      OutputLength = ZedkTextFit (LinePos->Buffer, MaxStr - 1, TotalColumn, TotalRow - 1, StartColumn, 0);')
    start = text.index('    if (Update != (UINTN)-1) {')
    end = text.index('    //\n    // Set the cursor position for this key', start)
    text = text[:start] + '''    if (Update != (UINTN)-1) {
      StringLen = StrLen (CurrentString);
      if (Delete != 0) {
        ZeroMem (CurrentString + StringLen, Delete * sizeof (CHAR16));
      }
      if (StringCurPos > StringLen) {
        StringCurPos = StringLen;
      }

      NewTailColumn = StartColumn;
      NewTailRow    = StartRow;
      ZedkTextAdvance (CurrentString, StringLen, TotalColumn, &NewTailColumn, &NewTailRow);
      ClearCells = 0;
      if ((OldTailRow * TotalColumn + OldTailColumn) > (NewTailRow * TotalColumn + NewTailColumn)) {
        ClearCells = (OldTailRow - NewTailRow) * TotalColumn + OldTailColumn - NewTailColumn;
      }

      ShellPrintEx ((INT32)StartColumn, (INT32)StartRow, L"%s", CurrentString);
      while (ClearCells != 0) {
        ShellPrintEx (-1, -1, L" ");
        ClearCells--;
      }

      TailRow = MAX (OldTailRow, NewTailRow);
      if (TailRow >= TotalRow) {
        StartRow = StartRow > TailRow - TotalRow ? StartRow - (TailRow - TotalRow + 1) : 0;
      }

      Update = (UINTN)-1;
      Delete = 0;
    }

    Row    = StartRow;
    Column = StartColumn;
    ZedkTextAdvance (CurrentString, StringCurPos, TotalColumn, &Column, &Row);

''' + text[end:]
    text = replace_once(text, '  UINTN        LineCount;', '  UINTN        LineCount;\n  UINTN        HistoryColumn;')
    text = replace_once(text, '    LineCount = ((StrLen (Node->Buffer) + StartColumn + 1) / TotalCols) + 1;', '''    LineCount = 0;
    HistoryColumn = StartColumn + 1;
    ZedkTextAdvance (Node->Buffer, MAX_UINTN, TotalCols, &HistoryColumn, &LineCount);
    LineCount++;''')
    return path, original, text


if __name__ == '__main__':
    changes = [('ShellPkg/Include/Library/ZedkTextWidth.h', '', WIDTH_HEADER)]
    changes += [logger_changes(), input_bar_changes(), editor_changes(), stdin_width_changes()]
    write_patch('shell-display-width.patch', changes)
