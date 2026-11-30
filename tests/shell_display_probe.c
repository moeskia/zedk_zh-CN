#include <Uefi.h>
#include <Protocol/SimpleFileSystem.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "width.h"

typedef struct {
  LIST_ENTRY Link;
  CHAR16 *Buffer;
} BUFFER_LIST;

typedef struct {
  LIST_ENTRY Link;
  CHAR16 *FileName;
} EFI_SHELL_FILE_INFO;

typedef struct {
  EFI_STATUS (EFIAPI *FreeFileList)(EFI_SHELL_FILE_INFO **List);
} TEST_SHELL_PROTOCOL;

struct {
  struct {
    BUFFER_LIST CommandHistory;
    BOOLEAN InsertMode;
  } ViewingSettings;
  VOID *ConsoleInfo;
  TEST_SHELL_PROTOCOL *NewEfiShellProtocol;
} ShellInfoObject;

STATIC EFI_SYSTEM_TABLE mSystemTable;
STATIC EFI_BOOT_SERVICES mBootServices;
EFI_SYSTEM_TABLE *gST = &mSystemTable;
EFI_BOOT_SERVICES *gBS = &mBootServices;
STATIC EFI_SIMPLE_TEXT_OUTPUT_MODE mMode;
STATIC EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL mConOut;
STATIC EFI_SIMPLE_TEXT_INPUT_PROTOCOL mConIn;
STATIC EFI_INPUT_KEY *mKeys;
STATIC UINTN mKeyCount;
STATIC UINTN mKeyIndex;
STATIC UINTN mLastColumn;
STATIC UINTN mLastRow;
STATIC BUFFER_LIST mHistory;
STATIC EFI_SHELL_FILE_INFO mTabHead;
STATIC EFI_SHELL_FILE_INFO mTabItem;
STATIC CHAR16 *mTabFileName = L"中文.efi";
STATIC UINTN mFailures;

#define DEBUG_CODE(Code)
#define ASSERT(Expression) do { if (!(Expression)) { fprintf(stderr, "assert: %s\n", #Expression); exit(2); } } while (0)
#define CHECK(Expression) do { if (!(Expression)) { fprintf(stderr, "FAIL line %d: %s\n", __LINE__, #Expression); mFailures++; } } while (0)

STATIC UINTN StrLen (CONST CHAR16 *Text)
{
  UINTN Length = 0;
  while (Text[Length] != 0) { Length++; }
  return Length;
}

STATIC CHAR16 *StrStr (CONST CHAR16 *Text, CONST CHAR16 *Search)
{
  UINTN Length = StrLen (Search);
  for (; *Text != 0; Text++) {
    if (memcmp (Text, Search, Length * sizeof (CHAR16)) == 0) {
      return (CHAR16 *)Text;
    }
  }
  return NULL;
}

STATIC VOID *AllocateZeroPool (UINTN Size) { return calloc (1, Size); }
STATIC VOID FreePool (VOID *Memory) { free (Memory); }
STATIC VOID ZeroMem (VOID *Memory, UINTN Size) { memset (Memory, 0, Size); }
STATIC VOID CopyMem (VOID *Dest, CONST VOID *Source, UINTN Size) { memmove (Dest, Source, Size); }
STATIC LIST_ENTRY *GetFirstNode (CONST LIST_ENTRY *Head) { return Head->ForwardLink; }
STATIC LIST_ENTRY *GetNextNode (CONST LIST_ENTRY *Head, CONST LIST_ENTRY *Node) { (VOID)Head; return Node->ForwardLink; }
STATIC LIST_ENTRY *GetPreviousNode (CONST LIST_ENTRY *Head, CONST LIST_ENTRY *Node) { (VOID)Head; return Node->BackLink; }
STATIC BOOLEAN IsNull (CONST LIST_ENTRY *Head, CONST LIST_ENTRY *Node) { return Head == Node; }
STATIC VOID ConsoleLoggerDisplayHistory (BOOLEAN Next, UINTN Count, VOID *Info) { (VOID)Next; (VOID)Count; (VOID)Info; }
STATIC VOID ConsoleLoggerStopHistory (VOID *Info) { (VOID)Info; }
STATIC VOID PrintCommandHistory (UINTN Columns, UINTN Rows, UINTN Column) { (VOID)Columns; (VOID)Rows; (VOID)Column; }
STATIC VOID AddLineToCommandHistory (CONST CHAR16 *Text) { (VOID)Text; }

STATIC EFI_STATUS EFIAPI QueryMode (EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This, UINTN Mode, UINTN *Columns, UINTN *Rows)
{
  (VOID)This; (VOID)Mode;
  *Columns = 12; *Rows = 6;
  return EFI_SUCCESS;
}

STATIC EFI_STATUS EFIAPI SetCursor (EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *This, UINTN Column, UINTN Row)
{
  (VOID)This;
  CHECK (Column < 12 && Row < 6);
  mMode.CursorColumn = (INT32)Column;
  mMode.CursorRow = (INT32)Row;
  mLastColumn = Column; mLastRow = Row;
  return EFI_SUCCESS;
}

STATIC VOID PrintText (CONST CHAR16 *Text)
{
  UINTN Column = mMode.CursorColumn;
  UINTN Row = mMode.CursorRow;
  UINTN Index;
  for (Index = 0; Text[Index] != 0; Index++) {
    if (Text[Index] == L'\n') {
      Column = 0; Row++;
    } else {
      ZedkTextAdvance (Text + Index, 1, 12, &Column, &Row);
    }
    if (Row >= 6) { Row = 5; }
  }
  mMode.CursorColumn = (INT32)Column;
  mMode.CursorRow = (INT32)Row;
}

STATIC UINTN ShellPrintEx (INT32 Column, INT32 Row, CONST CHAR16 *Format, ...)
{
  va_list Args;
  if (Column >= 0 && Row >= 0) { SetCursor (&mConOut, (UINTN)Column, (UINTN)Row); }
  va_start (Args, Format);
  if (Format[0] == L'%' && Format[1] == L's') {
    PrintText (va_arg (Args, CHAR16 *));
  } else if (Format[0] == L'%') {
    PrintText (L"\n");
  } else {
    PrintText (Format);
  }
  va_end (Args);
  return 0;
}

STATIC EFI_STATUS EFIAPI WaitForEvent (UINTN Count, EFI_EVENT *Events, UINTN *Index)
{
  (VOID)Count; (VOID)Events; *Index = 0; return EFI_SUCCESS;
}

STATIC EFI_STATUS EFIAPI ReadKey (EFI_SIMPLE_TEXT_INPUT_PROTOCOL *This, EFI_INPUT_KEY *Key)
{
  (VOID)This;
  if (mKeyIndex >= mKeyCount) { return EFI_DEVICE_ERROR; }
  *Key = mKeys[mKeyIndex++];
  return EFI_SUCCESS;
}

STATIC EFI_STATUS EFIAPI FreeFileList (EFI_SHELL_FILE_INFO **List)
{
  *List = NULL; return EFI_SUCCESS;
}

STATIC EFI_STATUS CreateTabCompletionList (CHAR16 *Text, UINTN Length, UINTN Size, EFI_SHELL_FILE_INFO **List, UINTN *Position)
{
  UINTN Index;
  (VOID)Size;
  *Position = 0;
  for (Index = 0; Index < Length; Index++) {
    if (Text[Index] == L' ') { *Position = Index + 1; }
  }
  mTabHead.Link.ForwardLink = mTabHead.Link.BackLink = &mTabItem.Link;
  mTabItem.Link.ForwardLink = mTabItem.Link.BackLink = &mTabHead.Link;
  mTabItem.FileName = mTabFileName;
  *List = &mTabHead;
  return EFI_SUCCESS;
}

#include "shell_stdin.c"
#include "acpi_utf8.c"

STATIC VOID RunInput (EFI_INPUT_KEY *Keys, UINTN Count, CONST CHAR16 *Expected, UINTN Column, UINTN Row, CONST CHAR16 *History)
{
  CHAR16 Buffer[128];
  UINTN Size = sizeof (Buffer);
  EFI_STATUS Status;
  LIST_ENTRY *Head = &ShellInfoObject.ViewingSettings.CommandHistory.Link;

  Head->ForwardLink = Head->BackLink = Head;
  if (History != NULL) {
    mHistory.Link.ForwardLink = mHistory.Link.BackLink = Head;
    mHistory.Buffer = (CHAR16 *)History;
    Head->ForwardLink = Head->BackLink = &mHistory.Link;
  }
  ShellInfoObject.ViewingSettings.InsertMode = TRUE;
  mMode.CursorColumn = 9; mMode.CursorRow = 4;
  mKeys = Keys; mKeyCount = Count; mKeyIndex = 0;
  Status = FileInterfaceStdInRead (NULL, &Size, Buffer);
  CHECK (!EFI_ERROR (Status));
  CHECK (Size == StrLen (Expected) * sizeof (CHAR16));
  CHECK (memcmp (Buffer, Expected, Size) == 0);
  for (UINTN Index = Size / sizeof (CHAR16); Index < 51; Index++) {
    CHECK (Buffer[Index] == 0);
  }
  CHECK (mLastColumn == Column);
  CHECK (mLastRow == Row);
}

int main (void)
{
  TEST_SHELL_PROTOCOL Shell = { FreeFileList };
  UINTN Column, Row;
  CHAR16 Unicode[16];
  EFI_INPUT_KEY Edit[] = {{0,L'A'},{0,0x4E2D},{0,L'B'},{SCAN_LEFT,0},{0,L'X'},{SCAN_HOME,0},{SCAN_RIGHT,0},{SCAN_DELETE,0},{SCAN_END,0},{0,L'\r'}};
  EFI_INPUT_KEY Backspace[] = {{0,L'A'},{0,0x4E2D},{0,L'B'},{SCAN_LEFT,0},{0,L'\b'},{0,L'\r'}};
  EFI_INPUT_KEY Completion[] = {{0,L'e'},{0,L' '},{0,L'\t'},{0,L'\r'}};
  EFI_INPUT_KEY Recall[] = {{SCAN_UP,0},{SCAN_LEFT,0},{0,L'\b'},{0,L'\r'}};
  EFI_INPUT_KEY Overwrite[] = {{0,0x4E2D},{SCAN_HOME,0},{SCAN_INSERT,0},{0,L'A'},{0,L'\r'}};
  EFI_INPUT_KEY Clear[] = {{0,L'A'},{0,0x4E2D},{SCAN_ESC,0},{0,L'\r'}};
  EFI_INPUT_KEY ClearAndType[] = {{0,L'd'},{0,L'i'},{0,L'r'},{0,L' '},{0,L'f'},{SCAN_ESC,0},{0,L'l'},{0,L's'},{0,L'\r'}};
  EFI_INPUT_KEY ShortRecall[] = {{0,L'd'},{0,L'i'},{0,L'r'},{0,L' '},{0,L'f'},{SCAN_UP,0},{0,L'x'},{0,L'\r'}};
  EFI_INPUT_KEY ShortCompletion[] = {{0,L'd'},{0,L'i'},{0,L'r'},{0,L' '},{0,L'a'},{0,L'b'},{0,L'c'},{0,L'd'},{0,L'e'},{0,L'f'},{0,L'\t'},{0,L'x'},{0,L'\r'}};

  gST->ConOut = &mConOut; gST->ConIn = &mConIn;
  mConOut.Mode = &mMode; mConOut.QueryMode = QueryMode; mConOut.SetCursorPosition = SetCursor;
  mConIn.ReadKeyStroke = ReadKey; gBS->WaitForEvent = WaitForEvent;
  ShellInfoObject.NewEfiShellProtocol = &Shell;
  CHECK (ZedkTextWidth (L"A中B", MAX_UINTN) == 4);
  Column = 11; Row = 0;
  ZedkTextAdvance (L"中B", MAX_UINTN, 12, &Column, &Row);
  CHECK (Column == 3 && Row == 1);
  CHECK (ZedkTextFit (L"中B", 2, 12, 1, 11, 0) == 0);
  CHECK (ZedkTextFit (L"A中B", 4, 12, 2, 9, 0) == 3);
  CHECK (ZedkUtf8ToChar16 ("A\xE4\xB8\xAD" "B", Unicode, 16) == 3);
  CHECK (Unicode[0] == L'A' && Unicode[1] == 0x4E2D && Unicode[2] == L'B' && Unicode[3] == 0);
  CHECK (ZedkUtf8ToChar16 ("\xE4" "A", Unicode, 16) == 2 && Unicode[0] == 0xFFFD && Unicode[1] == L'A');
  CHECK (ZedkUtf8ToChar16 ("\xC0\x80", Unicode, 16) == 1 && Unicode[0] == 0xFFFD);
  CHECK (ZedkUtf8ToChar16 ("\xF0\x9F\x98\x80", Unicode, 16) == 2 && Unicode[0] == 0xD83D && Unicode[1] == 0xDE00);
  CHECK (ZedkUtf8ToChar16 ("ABC", Unicode, 1) == 0 && Unicode[0] == 0);
  CHECK (ZedkUtf8ToChar16 (NULL, Unicode, 16) == 0 && Unicode[0] == 0);

  RunInput (Edit, ARRAY_SIZE (Edit), L"AXB", 0, 5, NULL);
  RunInput (Backspace, ARRAY_SIZE (Backspace), L"AB", 11, 4, NULL);
  RunInput (Completion, ARRAY_SIZE (Completion), L"e 中文.efi", 8, 5, NULL);
  RunInput (Recall, ARRAY_SIZE (Recall), L"中文令", 4, 5, L"中文命令");
  RunInput (Overwrite, ARRAY_SIZE (Overwrite), L"A", 10, 4, NULL);
  RunInput (Clear, ARRAY_SIZE (Clear), L"", 9, 4, NULL);
  RunInput (ClearAndType, ARRAY_SIZE (ClearAndType), L"ls", 11, 4, NULL);
  RunInput (ShortRecall, ARRAY_SIZE (ShortRecall), L"lsx", 0, 5, L"ls");
  mTabFileName = L"f";
  RunInput (ShortCompletion, ARRAY_SIZE (ShortCompletion), L"dir fx", 3, 5, NULL);
  if (mFailures != 0) { return 1; }
  puts ("ALL PASS: Shell CJK editing, completion, history, wrapping and ACPI UTF-8");
  return 0;
}
