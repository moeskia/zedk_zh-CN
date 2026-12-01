#include <Uefi.h>
#include <Library/ZedkLocalizationLib.h>

typedef struct {
  EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *Output;
  EFI_TEXT_STRING Original;
} CONSOLE_HOOK;

static CONSOLE_HOOK mConsole[2];
static EFI_BOOT_SERVICES *mBs;
static CONST UINT8 *mWide;
static UINTN mWideCount;
static BOOLEAN mBusy;

static UINT16 Read16 (CONST UINT8 *Data) { return (UINT16)(Data[0] | (Data[1] << 8)); }

static BOOLEAN IsWide (CHAR16 Character)
{
  UINTN First = 0, Last = mWideCount;
  while (First < Last) {
    UINTN Middle = First + (Last - First) / 2;
    UINT16 Code = Read16 (mWide + Middle * 44);
    if (Code == Character) return TRUE;
    if (Code < Character) First = Middle + 1; else Last = Middle;
  }
  return FALSE;
}

static EFI_STATUS CallOriginal (CONSOLE_HOOK *Hook, EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *Output, CHAR16 *String)
{
  BOOLEAN Reentrant = mBusy;
  EFI_STATUS Status;
  mBusy = TRUE;
  Status = Hook->Original (Output, String);
  mBusy = Reentrant;
  return Status;
}

static EFI_STATUS OutputWide (CONSOLE_HOOK *Hook, EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *Output, CHAR16 Character)
{
  EFI_SIMPLE_TEXT_OUTPUT_MODE *Mode = Output->Mode;
  CHAR16 Glyph[2] = { Character, CHAR_NULL };
  CHAR16 NewLine[3] = { CHAR_CARRIAGE_RETURN, CHAR_LINEFEED, CHAR_NULL };
  UINTN Columns, Rows, Column, Row, TargetColumn;
  EFI_STATUS Status;
  if (!Mode || !Output->QueryMode || !Output->SetCursorPosition || Mode->Mode < 0 ||
      EFI_ERROR (Output->QueryMode (Output, (UINTN)Mode->Mode, &Columns, &Rows)) ||
      Columns < 2 || Rows == 0 || Mode->CursorColumn < 0 || Mode->CursorRow < 0 ||
      (UINTN)Mode->CursorColumn >= Columns || (UINTN)Mode->CursorRow >= Rows)
  {
    return CallOriginal (Hook, Output, Glyph);
  }

  if ((UINTN)Mode->CursorColumn + 2 > Columns) {
    Status = CallOriginal (Hook, Output, NewLine);
    if (EFI_ERROR (Status)) return Status;
  }

  Column = (UINTN)Mode->CursorColumn;
  Row = (UINTN)Mode->CursorRow;
  Status = CallOriginal (Hook, Output, Glyph);
  if (EFI_ERROR (Status)) return Status;
  TargetColumn = Column + 2;
  if (TargetColumn < Columns) {
    if ((UINTN)Mode->CursorRow == Row && (UINTN)Mode->CursorColumn < TargetColumn) {
      EFI_STATUS CursorStatus = Output->SetCursorPosition (Output, TargetColumn, Row);
      // A splitter may report a failing child after updating the console cursor.
      if (EFI_ERROR (CursorStatus) &&
          ((UINTN)Mode->CursorColumn != TargetColumn || (UINTN)Mode->CursorRow != Row)) return CursorStatus;
    }
  } else if (TargetColumn == Columns) {
    BOOLEAN Wrapped = (Mode->CursorColumn == 0) &&
                     (((UINTN)Mode->CursorRow == Row + 1) ||
                      (Row + 1 == Rows && (UINTN)Mode->CursorRow == Row));
    if (!Wrapped) {
      EFI_STATUS WrapStatus = CallOriginal (Hook, Output, NewLine);
      if (EFI_ERROR (WrapStatus)) return WrapStatus;
      if (Status == EFI_SUCCESS) Status = WrapStatus;
    }
  }
  return Status;
}

static EFI_STATUS EFIAPI OutputString (EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *Output, CHAR16 *String)
{
  CONSOLE_HOOK *Hook = NULL;
  UINTN Length = 0, Used = 0, RunStart = 0;
  BOOLEAN HasWidthControl = FALSE, HasWide = FALSE, ResetWide;
  CHAR16 *Filtered;
  EFI_STATUS Status = EFI_SUCCESS, Result = EFI_SUCCESS;
  for (UINTN Index = 0; Index < 2; Index++) if (mConsole[Index].Output == Output) Hook = &mConsole[Index];
  if (!Hook || !Hook->Original) return EFI_NOT_STARTED;
  if (!String) return Hook->Original (Output, String);
  ResetWide = Output->Mode && (Output->Mode->Attribute & 0x80);
  if (ResetWide) {
    UINTN Attribute = (UINTN)Output->Mode->Attribute & ~0x80;
    if (Output->SetAttribute) {
      Status = Output->SetAttribute (Output, Attribute);
      if (EFI_ERROR (Status)) return Status;
    } else Output->Mode->Attribute = (INT32)Attribute;
  }
  if (mBusy) {
    while (String[Length]) {
      if (String[Length] == 0xFFF0 || String[Length] == 0xFFF1) HasWidthControl = TRUE;
      Length++;
    }
    if (!HasWidthControl) return Hook->Original (Output, String);
    if (Length > MAX_UINTN / sizeof (CHAR16) - 1) return EFI_OUT_OF_RESOURCES;
    Status = mBs->AllocatePool (EfiBootServicesData, (Length + 1) * sizeof (CHAR16), (VOID **)&Filtered);
    if (EFI_ERROR (Status)) return Status;
    for (UINTN Index = 0; Index < Length; Index++)
      if (String[Index] != 0xFFF0 && String[Index] != 0xFFF1) Filtered[Used++] = String[Index];
    Filtered[Used] = CHAR_NULL;
    Status = Hook->Original (Output, Filtered);
    mBs->FreePool (Filtered);
    return Status;
  }
  while (String[Length]) {
    if (String[Length] == 0xFFF0 || String[Length] == 0xFFF1) HasWidthControl = TRUE;
    else if (IsWide (String[Length])) HasWide = TRUE;
    Length++;
  }
  if (!HasWidthControl && !HasWide) return CallOriginal (Hook, Output, String);
  if (Length > MAX_UINTN / sizeof (CHAR16) - 1) return EFI_OUT_OF_RESOURCES;
  Status = mBs->AllocatePool (EfiBootServicesData, (Length + 1) * sizeof (CHAR16), (VOID **)&Filtered);
  if (EFI_ERROR (Status)) return Status;
  for (UINTN Index = 0; Index < Length; Index++)
    if (String[Index] != 0xFFF0 && String[Index] != 0xFFF1) Filtered[Used++] = String[Index];
  Filtered[Used] = CHAR_NULL;
  if (!HasWide) {
    if (Used != 0) Status = CallOriginal (Hook, Output, Filtered);
  } else {
    // Some vendor consoles draw EDK II width controls as glyphs; correct the cursor instead.
    for (UINTN Index = 0; Index < Used; Index++) {
      if (!IsWide (Filtered[Index])) continue;
      if (Index > RunStart) {
        CHAR16 Saved = Filtered[Index];
        Filtered[Index] = CHAR_NULL;
        Status = CallOriginal (Hook, Output, Filtered + RunStart);
        Filtered[Index] = Saved;
        if (EFI_ERROR (Status)) break;
        if (Status != EFI_SUCCESS) Result = Status;
      }
      Status = OutputWide (Hook, Output, Filtered[Index]);
      if (EFI_ERROR (Status)) break;
      if (Status != EFI_SUCCESS) Result = Status;
      RunStart = Index + 1;
    }
    if (!EFI_ERROR (Status) && RunStart < Used) Status = CallOriginal (Hook, Output, Filtered + RunStart);
  }
  mBs->FreePool (Filtered);
  return Status != EFI_SUCCESS ? Status : Result;
}

EFI_STATUS RuntimeConsoleStart (EFI_BOOT_SERVICES *BootServices, EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *Output)
{
  UINTN Narrow, Wide, Length, Slot = 2;
  if (!BootServices || !Output || !Output->OutputString || g_simple_font_pkg_len < 8) return EFI_INVALID_PARAMETER;
  for (UINTN Index = 0; Index < 2; Index++) {
    if (mConsole[Index].Output == Output) return EFI_ALREADY_STARTED;
    if (!mConsole[Index].Output && Slot == 2) Slot = Index;
  }
  if (Slot == 2) return EFI_OUT_OF_RESOURCES;
  Narrow = Read16 (g_simple_font_pkg + 4); Wide = Read16 (g_simple_font_pkg + 6);
  Length = g_simple_font_pkg[0] | ((UINTN)g_simple_font_pkg[1] << 8) | ((UINTN)g_simple_font_pkg[2] << 16);
  if (g_simple_font_pkg[3] != 7 || Length != g_simple_font_pkg_len || 8 + Narrow * 22 + Wide * 44 != Length) return EFI_COMPROMISED_DATA;
  mBs = BootServices; mWide = g_simple_font_pkg + 8 + Narrow * 22; mWideCount = Wide;
  for (UINTN Index = 1; Index < Wide; Index++) if (Read16 (mWide + (Index - 1) * 44) >= Read16 (mWide + Index * 44)) return EFI_COMPROMISED_DATA;
  mConsole[Slot].Output = Output; mConsole[Slot].Original = Output->OutputString;
  Output->OutputString = OutputString;
  return EFI_SUCCESS;
}

VOID RuntimeConsoleStop (VOID)
{
  for (UINTN Index = 0; Index < 2; Index++) {
    if (mConsole[Index].Output && mConsole[Index].Output->OutputString == OutputString) mConsole[Index].Output->OutputString = mConsole[Index].Original;
    mConsole[Index].Output = NULL; mConsole[Index].Original = NULL;
  }
  mWide = NULL; mWideCount = 0; mBs = NULL; mBusy = FALSE;
}
