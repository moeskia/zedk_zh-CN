#include <Uefi.h>
#include <Protocol/SimpleTextInEx.h>
#include <assert.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "width.h"
#include "setup-text.h"

STATIC EFI_SYSTEM_TABLE mSystemTable;
STATIC EFI_BOOT_SERVICES mBootServices;
EFI_SYSTEM_TABLE *gST = &mSystemTable;
EFI_BOOT_SERVICES *gBS = &mBootServices;
STATIC EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL mConOut;
STATIC EFI_SIMPLE_TEXT_OUTPUT_MODE mMode;
STATIC EFI_SIMPLE_TEXT_INPUT_EX_PROTOCOL mInput;
STATIC EFI_SIMPLE_TEXT_INPUT_EX_PROTOCOL *mTextInEx = &mInput;
STATIC UINTN mKeyReads;
STATIC UINTN mEchoes;
STATIC UINTN mPrintedColumns;
STATIC UINTN mAllocations;
STATIC BOOLEAN mSawChinese;
STATIC BOOLEAN mSawAscii;
STATIC CHAR16 *mPrompt;
STATIC CHAR16 mAnswer[64];
STATIC CHAR16 *mReturnString = mAnswer;
STATIC UINTN StringSize;

#define CHAR_NULL 0
#define ASSERT assert
#define STRING_TOKEN(Token) 0
#define gShellDebug1HiiHandle NULL

STATIC UINTN StrLen (CONST CHAR16 *Text)
{
  UINTN Count = 0;
  while (Text[Count] != 0) { Count++; }
  return Count;
}

STATIC VOID *AllocatePool (UINTN Size)
{
  UINTN *Raw = malloc (sizeof (UINTN) + Size + 8192);
  assert (Raw != NULL);
  *Raw = Size;
  memset ((UINT8 *)(Raw + 1) + Size, 0xA5, 8192);
  mAllocations++;
  return Raw + 1;
}

STATIC VOID *AllocateZeroPool (UINTN Size)
{
  VOID *Memory = AllocatePool (Size);
  memset (Memory, 0, Size);
  return Memory;
}

STATIC VOID FreePool (VOID *Memory)
{
  UINTN *Raw = (UINTN *)Memory - 1;
  UINT8 *Guard = (UINT8 *)Memory + *Raw;
  for (UINTN Index = 0; Index < 8192; Index++) { assert (Guard[Index] == 0xA5); }
  mAllocations--;
  free (Raw);
}

STATIC VOID CopyMem (VOID *Dest, CONST VOID *Source, UINTN Size) { memmove (Dest, Source, Size); }
STATIC VOID SetUnicodeMem (CHAR16 *Dest, UINTN Count, CHAR16 Value)
{
  for (UINTN Index = 0; Index < Count; Index++) { Dest[Index] = Value; }
}
STATIC VOID SetMem16 (VOID *Dest, UINTN Bytes, UINT16 Value) { SetUnicodeMem (Dest, Bytes / 2, Value); }

typedef struct { UINTN Column; } POSITION;
typedef struct { CHAR16 *Buffer; UINTN Size; } EFI_EDITOR_LINE;
STATIC struct { POSITION LowVisibleRange; } FileBuffer;
STATIC struct { POSITION ScreenSize; } MainEditor;

STATIC VOID ShellCopySearchAndReplace (CHAR16 *Source, CHAR16 *Dest, UINTN Bytes, CHAR16 *Find, CHAR16 *Replace, BOOLEAN A, BOOLEAN B)
{
  (VOID)Find; (VOID)Replace; (VOID)A; (VOID)B;
  assert ((StrLen (Source) + 1) * sizeof (CHAR16) <= Bytes);
  CopyMem (Dest, Source, (StrLen (Source) + 1) * sizeof (CHAR16));
}

STATIC UINTN ShellPrintEx (INT32 Column, INT32 Row, CHAR16 *Format, ...)
{
  va_list Args;
  (VOID)Column; (VOID)Row; (VOID)Format;
  va_start (Args, Format);
  mPrintedColumns = ZedkTextWidth (va_arg (Args, CHAR16 *), MAX_UINTN);
  va_end (Args);
  return 0;
}

#include "editor_line.c"

STATIC EFI_STATUS EFIAPI Cursor (EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This, UINTN Column, UINTN Row)
{
  (VOID)This; (VOID)Column; (VOID)Row; return EFI_SUCCESS;
}
STATIC EFI_STATUS EFIAPI Attribute (EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This, UINTN Value)
{
  (VOID)This; mMode.Attribute = (INT32)Value; return EFI_SUCCESS;
}
STATIC EFI_STATUS EFIAPI EnableCursor (EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This, BOOLEAN Visible)
{
  (VOID)This; mMode.CursorVisible = Visible; return EFI_SUCCESS;
}

typedef struct { UINT8 OpCode; } OPCODE;
typedef struct { OPCODE *OpCode; } TAG;
typedef struct { TAG *ThisTag; } UI_MENU_OPTION;
STATIC struct { UINTN LeftColumn, RightColumn, TopRow, BottomRow; } gStatementDimensions = {0, 24, 0, 15};
#define EFI_IFR_PASSWORD_OP 8
STATIC CHAR16 gMiniString[] = {0};
STATIC CHAR16 gPressEnter[] = {0};
STATIC VOID GetFieldFromOp (OPCODE *Op, UINTN *Minimum, UINTN *Maximum)
{
  (VOID)Op; *Minimum = 0; *Maximum = 1024;
}
STATIC VOID PrintStringAt (UINTN Column, UINTN Row, CHAR16 *Text)
{
  (VOID)Column; (VOID)Row;
  assert (ZedkTextColumns (Text, MAX_UINTN) <= 21);
  for (UINTN Index = 0; Text[Index] != 0; Index++) {
    if (Text[Index] == 0x4E2D) { mSawChinese = TRUE; }
    if (Text[Index] == L'A') { mSawAscii = TRUE; }
  }
}
STATIC VOID CreateMultiStringPopUp (UINTN Width, UINTN Lines, ...) { (VOID)Width; (VOID)Lines; }
STATIC VOID CreateDialog (EFI_INPUT_KEY *Key, ...) { Key->UnicodeChar = CHAR_CARRIAGE_RETURN; }
STATIC EFI_STATUS WaitForKeyStroke (EFI_INPUT_KEY *Key)
{
  Key->ScanCode = SCAN_ESC; Key->UnicodeChar = 0; return EFI_SUCCESS;
}

#include "read_string.c"

typedef union {
  struct { UINT32 Foreground : 4; UINT32 Background : 3; } Colors;
  UINTN Data;
} INPUT_BAR_COLOR_UNION;
STATIC VOID EditorClearLine (UINTN A, UINTN B, UINTN C) { (VOID)A; (VOID)B; (VOID)C; }
STATIC VOID ShellPrintHiiDefaultEx (UINTN Token, VOID *Handle, CHAR16 *Prompt) { (VOID)Token; (VOID)Handle; (VOID)Prompt; }
STATIC VOID InputBarPrintInput (UINTN Column, UINTN Row) { (VOID)Column; (VOID)Row; mEchoes++; }
STATIC EFI_STATUS EFIAPI WaitForEvent (UINTN Count, EFI_EVENT *Events, UINTN *Index)
{
  (VOID)Count; (VOID)Events; *Index = 0; return EFI_SUCCESS;
}
STATIC EFI_STATUS EFIAPI ReadKey (EFI_SIMPLE_TEXT_INPUT_EX_PROTOCOL *This, EFI_KEY_DATA *Key)
{
  (VOID)This;
  memset (Key, 0, sizeof (*Key));
  Key->Key.UnicodeChar = mKeyReads++ == 0 ? L'Y' : CHAR_CARRIAGE_RETURN;
  assert (mKeyReads <= 2);
  return EFI_SUCCESS;
}

#include "input_bar.c"

int main (void)
{
  CHAR16 Markers[1027];
  EFI_EDITOR_LINE Line = {Markers, 1026};
  OPCODE Op = {0}; TAG Tag = {&Op}; UI_MENU_OPTION Menu = {&Tag};
  CHAR16 *Prompts[] = { L"文件已修改。是否保存（Y=是/N=否/C=取消）？", L"是否继续查找（Y=是/N=否）？", L"是否替换（Y=是/N=否/A=全部/C=取消）？", L"缓冲区已修改。是否保存（Y=是/N=否/C=取消）？" };
  gST->ConOut = &mConOut; mConOut.Mode = &mMode;
  mConOut.SetCursorPosition = Cursor; mConOut.SetAttribute = Attribute; mConOut.EnableCursor = EnableCursor;
  gBS->WaitForEvent = WaitForEvent; mInput.ReadKeyStrokeEx = ReadKey;
  FileBuffer.LowVisibleRange.Column = 1; MainEditor.ScreenSize.Column = 20;
  for (UINTN Kind = 0; Kind < 3; Kind++) {
    for (UINTN Index = 0; Index < 1024; Index++) { Markers[Index] = Kind == 0 ? 0xFFF0 : (Kind == 1 ? 0xFFF1 : (Index % 2 ? L'A' : 0xFFF0)); }
    Markers[1024] = 0x4E2D; Markers[1025] = L'A'; Markers[1026] = 0;
    assert (FileBufferPrintLine (&Line, 1) == EFI_SUCCESS);
    assert (mPrintedColumns == MainEditor.ScreenSize.Column);
    mSawChinese = mSawAscii = FALSE;
    assert (ReadString (&Menu, L"输入", Markers) == EFI_DEVICE_ERROR);
    if (Kind < 2) { assert (mSawChinese && mSawAscii); }
    assert (mAllocations == 0);
  }
  for (UINTN Index = 0; Index < ARRAY_SIZE (Prompts); Index++) {
    mPrompt = Prompts[Index]; StringSize = 1; mKeyReads = mEchoes = 0;
    assert (InputBarRefresh (20, 80) == EFI_SUCCESS);
    assert (mKeyReads == 1 && mEchoes == 0 && mReturnString[0] == L'Y' && mReturnString[1] == 0);
  }
  mPrompt = L"搜索字符串："; StringSize = 40; mKeyReads = mEchoes = 0;
  assert (InputBarRefresh (20, 80) == EFI_SUCCESS);
  assert (mKeyReads == 2 && mEchoes == 1);
  puts ("ALL PASS: editor/control-marker bounds and localized single-key prompts");
  return 0;
}
