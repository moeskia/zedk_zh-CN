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

static EFI_STATUS EFIAPI OutputString (EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *Output, CHAR16 *String)
{
  CONSOLE_HOOK *Hook = NULL;
  UINTN Length = 0, Used = 0, Width = 0;
  BOOLEAN Wide = FALSE;
  CHAR16 *Encoded;
  EFI_STATUS Status;
  for (UINTN Index = 0; Index < 2; Index++) if (mConsole[Index].Output == Output) Hook = &mConsole[Index];
  if (!Hook || !Hook->Original) return EFI_NOT_STARTED;
  if (!String || mBusy) return Hook->Original (Output, String);
  while (String[Length]) { if (IsWide (String[Length])) Wide = TRUE; Length++; }
  if (!Wide && (!Output->Mode || !(Output->Mode->Attribute & 0x80))) return Hook->Original (Output, String);
  if (Length > (MAX_UINTN / sizeof (CHAR16) - 2) / 2) return EFI_OUT_OF_RESOURCES;
  Status = mBs->AllocatePool (EfiBootServicesData, (Length * 2 + 2) * sizeof (CHAR16), (VOID **)&Encoded);
  if (EFI_ERROR (Status)) return Status;
  for (UINTN Index = 0; Index < Length; Index++) {
    CHAR16 Character = String[Index];
    if (Character == 0xFFF0 || Character == 0xFFF1) continue;
    if (Character == 0x1B) {
      Encoded[Used++] = Character;
      if (Index + 1 < Length) {
        Character = String[++Index]; Encoded[Used++] = Character;
        if (Character == L'[') while (Index + 1 < Length) {
          Character = String[++Index]; Encoded[Used++] = Character;
          if (Character >= 0x40 && Character <= 0x7E) break;
        }
      }
      continue;
    }
    if (Character >= 0x20 && Character != 0x7F) {
      UINTN Next = IsWide (Character) ? 2 : 1;
      if (Next != Width) { Encoded[Used++] = Next == 2 ? 0xFFF1 : 0xFFF0; Width = Next; }
    }
    Encoded[Used++] = Character;
  }
  if (Width == 2) Encoded[Used++] = 0xFFF0;
  Encoded[Used] = 0;
  mBusy = TRUE;
  Status = Hook->Original (Output, Encoded);
  mBusy = FALSE;
  mBs->FreePool (Encoded);
  return Status;
}

EFI_STATUS RuntimeConsoleStart (EFI_BOOT_SERVICES *BootServices, EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *Output)
{
  UINTN Narrow, Wide, Length;
  if (!BootServices || !Output || !Output->OutputString || g_simple_font_pkg_len < 8) return EFI_INVALID_PARAMETER;
  for (UINTN Index = 0; Index < 2; Index++) if (mConsole[Index].Output == Output) return EFI_ALREADY_STARTED;
  Narrow = Read16 (g_simple_font_pkg + 4); Wide = Read16 (g_simple_font_pkg + 6);
  Length = g_simple_font_pkg[0] | ((UINTN)g_simple_font_pkg[1] << 8) | ((UINTN)g_simple_font_pkg[2] << 16);
  if (g_simple_font_pkg[3] != 7 || Length != g_simple_font_pkg_len || 8 + Narrow * 22 + Wide * 44 != Length) return EFI_COMPROMISED_DATA;
  mBs = BootServices; mWide = g_simple_font_pkg + 8 + Narrow * 22; mWideCount = Wide;
  for (UINTN Index = 1; Index < Wide; Index++) if (Read16 (mWide + (Index - 1) * 44) >= Read16 (mWide + Index * 44)) return EFI_COMPROMISED_DATA;
  for (UINTN Index = 0; Index < 2; Index++) if (!mConsole[Index].Output) {
    mConsole[Index].Output = Output; mConsole[Index].Original = Output->OutputString;
    Output->OutputString = OutputString;
    return EFI_SUCCESS;
  }
  return EFI_OUT_OF_RESOURCES;
}

VOID RuntimeConsoleStop (VOID)
{
  for (UINTN Index = 0; Index < 2; Index++) {
    if (mConsole[Index].Output && mConsole[Index].Output->OutputString == OutputString) mConsole[Index].Output->OutputString = mConsole[Index].Original;
    mConsole[Index].Output = NULL; mConsole[Index].Original = NULL;
  }
  mWide = NULL; mWideCount = 0; mBs = NULL; mBusy = FALSE;
}
