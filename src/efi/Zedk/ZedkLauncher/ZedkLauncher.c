#include <Uefi.h>
#include <Protocol/LoadedImage.h>
#include <Protocol/SimpleFileSystem.h>
#include <Protocol/FormBrowser2.h>
#include <Protocol/FormBrowserEx.h>
#include <Protocol/FormBrowserEx2.h>
#include <Protocol/HiiPopup.h>
#include <Protocol/DisplayProtocol.h>
#include <Protocol/ZedkSession.h>
#include <Library/DevicePathLib.h>
#include <Library/BaseLib.h>
#include <Library/MemoryAllocationLib.h>
#include <Library/UefiLib.h>
#include <Library/UefiBootServicesTableLib.h>
#include <Library/UefiRuntimeServicesTableLib.h>
#include <Library/ZedkLocalizationLib.h>

typedef struct PROTOCOL_BACKUP {
  EFI_HANDLE Handle;
  EFI_GUID *Guid;
  VOID *Interface;
  BOOLEAN Removed;
  BOOLEAN Pinned;
  struct PROTOCOL_BACKUP *Next;
} PROTOCOL_BACKUP;

static EFI_GUID *mBrowserProtocols[] = {
  &gEfiFormBrowser2ProtocolGuid,
  &gEdkiiFormBrowserExProtocolGuid,
  &gEdkiiFormBrowserEx2ProtocolGuid,
  &gEfiHiiPopupProtocolGuid,
  &gEdkiiFormDisplayEngineProtocolGuid
};
static PROTOCOL_BACKUP *mProtocols;
static PROTOCOL_BACKUP *mInstalled;
static EFI_GUID mBrowserHandleAnchorGuid = { 0x6fc4d450, 0x41f1, 0x4bb6, { 0xa0, 0xe1, 0xe5, 0x93, 0xc8, 0xaa, 0x7c, 0x12 } };
static BOOLEAN mCaptured;
static EFI_HANDLE mDevice;
static EFI_HANDLE mImage;
static ZEDK_SESSION_PROTOCOL mSession = { ZEDK_SESSION_REVISION, ZedkSessionSetup, FALSE };

static BOOLEAN MarkerExists (EFI_FILE_PROTOCOL *Root, CHAR16 *Name)
{
  EFI_FILE_PROTOCOL *File;
  EFI_STATUS Status = Root->Open (Root, &File, Name, EFI_FILE_MODE_READ, 0);
  if (EFI_ERROR (Status)) return FALSE;
  File->Close (File);
  return TRUE;
}

static EFI_STATUS StartFile (CHAR16 *Path, CHAR16 *Options, BOOLEAN Driver)
{
  EFI_DEVICE_PATH_PROTOCOL *DevicePath;
  EFI_LOADED_IMAGE_PROTOCOL *Loaded;
  EFI_HANDLE Image = NULL;
  EFI_STATUS Status;
  DevicePath = FileDevicePath (mDevice, Path);
  if (!DevicePath) return EFI_OUT_OF_RESOURCES;
  Status = gBS->LoadImage (FALSE, mImage, DevicePath, NULL, 0, &Image);
  FreePool (DevicePath);
  if (EFI_ERROR (Status)) {
    if (Image) gBS->UnloadImage (Image);
    return Status;
  }
  if (Options) {
    Status = gBS->HandleProtocol (Image, &gEfiLoadedImageProtocolGuid, (VOID **)&Loaded);
    if (EFI_ERROR (Status)) { gBS->UnloadImage (Image); return Status; }
    Loaded->LoadOptions = Options;
    Loaded->LoadOptionsSize = (UINT32)StrSize (Options);
  }
  Status = gBS->StartImage (Image, NULL, NULL);
  if (!Driver) gBS->UnloadImage (Image);
  return Status;
}

static EFI_STATUS BackupBrowser (VOID)
{
  EFI_STATUS Status;
  for (UINTN Index = 0; Index < ARRAY_SIZE (mBrowserProtocols); Index++) {
    EFI_HANDLE *Handles = NULL;
    UINTN Count = 0;
    Status = gBS->LocateHandleBuffer (ByProtocol, mBrowserProtocols[Index], NULL, &Count, &Handles);
    if (Status == EFI_NOT_FOUND) continue;
    if (EFI_ERROR (Status)) return Status;
    for (UINTN Item = 0; Item < Count; Item++) {
      PROTOCOL_BACKUP *Backup = AllocateZeroPool (sizeof (*Backup));
      if (!Backup) { FreePool (Handles); return EFI_OUT_OF_RESOURCES; }
      Backup->Handle = Handles[Item]; Backup->Guid = mBrowserProtocols[Index];
      Status = gBS->HandleProtocol (Backup->Handle, Backup->Guid, &Backup->Interface);
      if (EFI_ERROR (Status)) { FreePool (Backup); FreePool (Handles); return Status; }
      Backup->Next = mProtocols; mProtocols = Backup;
    }
    FreePool (Handles);
  }
  // Removing a handle's final protocol destroys it; keep its identity until restoration.
  for (PROTOCOL_BACKUP *Backup = mProtocols; Backup; Backup = Backup->Next) {
    BOOLEAN Pinned = FALSE;
    for (PROTOCOL_BACKUP *Other = mProtocols; Other != Backup; Other = Other->Next)
      if (Other->Handle == Backup->Handle && Other->Pinned) Pinned = TRUE;
    if (Pinned) continue;
    Status = gBS->InstallProtocolInterface (&Backup->Handle, &mBrowserHandleAnchorGuid, EFI_NATIVE_INTERFACE, &mSession);
    if (EFI_ERROR (Status)) return Status;
    Backup->Pinned = TRUE;
  }
  for (PROTOCOL_BACKUP *Backup = mProtocols; Backup; Backup = Backup->Next) {
    Status = gBS->UninstallProtocolInterface (Backup->Handle, Backup->Guid, Backup->Interface);
    if (EFI_ERROR (Status)) return Status;
    Backup->Removed = TRUE;
  }
  return EFI_SUCCESS;
}

static EFI_STATUS CaptureBrowser (VOID)
{
  for (UINTN Index = 0; Index < ARRAY_SIZE (mBrowserProtocols); Index++) {
    EFI_HANDLE *Handles = NULL;
    UINTN Count = 0;
    EFI_STATUS Status = gBS->LocateHandleBuffer (ByProtocol, mBrowserProtocols[Index], NULL, &Count, &Handles);
    if (Status == EFI_NOT_FOUND) continue;
    if (EFI_ERROR (Status)) return Status;
    for (UINTN Item = 0; Item < Count; Item++) {
      VOID *Interface;
      Status = gBS->HandleProtocol (Handles[Item], mBrowserProtocols[Index], &Interface);
      if (EFI_ERROR (Status)) { FreePool (Handles); return Status; }
      BOOLEAN Found = FALSE;
      for (PROTOCOL_BACKUP *Record = mInstalled; Record; Record = Record->Next)
        if (Record->Handle == Handles[Item] && Record->Guid == mBrowserProtocols[Index] && Record->Interface == Interface) Found = TRUE;
      if (Found) continue;
      PROTOCOL_BACKUP *Record = AllocateZeroPool (sizeof (*Record));
      if (!Record) { FreePool (Handles); return EFI_OUT_OF_RESOURCES; }
      Record->Handle = Handles[Item]; Record->Guid = mBrowserProtocols[Index]; Record->Interface = Interface;
      Record->Next = mInstalled; mInstalled = Record;
    }
    FreePool (Handles);
  }
  mCaptured = TRUE;
  return EFI_SUCCESS;
}

static EFI_STATUS RestoreBrowser (BOOLEAN DriversStarted)
{
  EFI_STATUS Result = EFI_SUCCESS;
  if (DriversStarted && !mCaptured) {
    Result = CaptureBrowser ();
    if (EFI_ERROR (Result)) return Result;
  }
  PROTOCOL_BACKUP **Next = &mInstalled;
  while (*Next) {
    PROTOCOL_BACKUP *Record = *Next;
    EFI_STATUS Status = gBS->UninstallProtocolInterface (Record->Handle, Record->Guid, Record->Interface);
    if (EFI_ERROR (Status) && Status != EFI_NOT_FOUND) {
      if (!EFI_ERROR (Result)) Result = Status;
      Next = &Record->Next;
      continue;
    }
    *Next = Record->Next;
    FreePool (Record);
  }
  if (mInstalled) return Result;
  BOOLEAN Pending = FALSE;
  for (PROTOCOL_BACKUP *Backup = mProtocols; Backup; Backup = Backup->Next) {
    if (Backup->Removed) {
      EFI_STATUS Status = gBS->InstallProtocolInterface (&Backup->Handle, Backup->Guid, EFI_NATIVE_INTERFACE, Backup->Interface);
      if (EFI_ERROR (Status)) {
        if (!EFI_ERROR (Result)) Result = Status;
        Pending = TRUE;
        continue;
      }
      Backup->Removed = FALSE;
    }
  }
  if (Pending) return Result;
  for (PROTOCOL_BACKUP *Backup = mProtocols; Backup; Backup = Backup->Next) {
    if (!Backup->Pinned) continue;
    EFI_STATUS Status = gBS->UninstallProtocolInterface (Backup->Handle, &mBrowserHandleAnchorGuid, &mSession);
    if (EFI_ERROR (Status) && Status != EFI_NOT_FOUND) {
      if (!EFI_ERROR (Result)) Result = Status;
      Pending = TRUE;
    } else Backup->Pinned = FALSE;
  }
  if (Pending) return Result;
  while (mProtocols) {
    PROTOCOL_BACKUP *Backup = mProtocols;
    mProtocols = Backup->Next;
    FreePool (Backup);
  }
  return Result;
}

static VOID RetryRestore (CONST CHAR16 *Format, EFI_STATUS Status)
{
  UINTN KeyIndex;
  EFI_INPUT_KEY Key;
  Print (Format, Status);
  gBS->WaitForEvent (1, &gST->ConIn->WaitForKey, &KeyIndex);
  gST->ConIn->ReadKeyStroke (gST->ConIn, &Key);
}

EFI_STATUS EFIAPI UefiMain (EFI_HANDLE ImageHandle, EFI_SYSTEM_TABLE *SystemTable)
{
  EFI_LOADED_IMAGE_PROTOCOL *Loaded;
  EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *Fs;
  EFI_FILE_PROTOCOL *Root = NULL;
  EFI_HANDLE SessionHandle = NULL;
  EFI_STATUS Status, Restored;
  BOOLEAN Font = FALSE, Console = FALSE, Hii = FALSE, Drivers = FALSE;
  BOOLEAN Preview = FALSE, OemPreview = FALSE;
  ZEDK_SESSION_PROTOCOL *Existing;
  (VOID)SystemTable;
  mImage = ImageHandle;
  Status = gBS->LocateProtocol (&gZedkSessionProtocolGuid, NULL, (VOID **)&Existing);
  if (!EFI_ERROR (Status)) return EFI_ALREADY_STARTED;
  Status = gBS->HandleProtocol (ImageHandle, &gEfiLoadedImageProtocolGuid, (VOID **)&Loaded);
  if (EFI_ERROR (Status)) return Status;
  mDevice = Loaded->DeviceHandle;
  Status = gBS->HandleProtocol (mDevice, &gEfiSimpleFileSystemProtocolGuid, (VOID **)&Fs);
  if (EFI_ERROR (Status)) return Status;
  Status = Fs->OpenVolume (Fs, &Root);
  if (EFI_ERROR (Status)) return Status;
  Preview = MarkerExists (Root, L"ZEDK_PREVIEW");
  OemPreview = MarkerExists (Root, L"ZEDK_OEM_PREVIEW");
  Root->Close (Root);
  Font = TRUE;
  Status = RuntimeFontStart (gBS, g_simple_font_pkg, g_simple_font_pkg_len);
  if (EFI_ERROR (Status)) goto Cleanup;
  Console = TRUE;
  Status = RuntimeConsoleStart (gBS, gST->ConOut);
  if (EFI_ERROR (Status)) goto Cleanup;
  if (gST->StdErr && gST->StdErr != gST->ConOut) {
    Status = RuntimeConsoleStart (gBS, gST->StdErr);
    if (EFI_ERROR (Status)) goto Cleanup;
  }
  Hii = TRUE;
  Status = RuntimeHiiStart (gBS);
  if (EFI_ERROR (Status)) goto Cleanup;
  Status = gBS->InstallProtocolInterface (&SessionHandle, &gZedkSessionProtocolGuid, EFI_NATIVE_INTERFACE, &mSession);
  if (EFI_ERROR (Status)) goto Cleanup;
  mSession.Active = TRUE;
  Status = BackupBrowser ();
  if (EFI_ERROR (Status)) goto Cleanup;
  Drivers = TRUE;
  Status = StartFile (L"\\SetupBrowser.efi", NULL, TRUE);
  if (EFI_ERROR (Status)) goto Cleanup;
  Status = StartFile (L"\\DisplayEngine.efi", NULL, TRUE);
  if (EFI_ERROR (Status)) goto Cleanup;
  Status = CaptureBrowser ();
  if (EFI_ERROR (Status)) goto Cleanup;
  do {
    mSession.Action = ZedkSessionSetup;
    Status = StartFile (OemPreview ? L"\\OemFormsPreview.efi" : L"\\UiApp.efi", NULL, FALSE);
    if (OemPreview || EFI_ERROR (Status) || mSession.Action == ZedkSessionContinue) break;
    if (mSession.Action == ZedkSessionShell) {
      Status = StartFile (L"\\Shell.efi", L"Shell.efi -nostartup", FALSE);
      if (EFI_ERROR (Status) || mSession.Action == ZedkSessionContinue) break;
    } else break;
  } while (TRUE);

Cleanup:
  mSession.Active = FALSE;
  if (SessionHandle) {
    do {
      Restored = gBS->UninstallProtocolInterface (SessionHandle, &gZedkSessionProtocolGuid, &mSession);
      if (Restored == EFI_NOT_FOUND) Restored = EFI_SUCCESS;
      if (EFI_ERROR (Restored)) {
        if (!EFI_ERROR (Status)) Status = Restored;
        RetryRestore (L"Zedk 会话恢复失败：%r。按任意键重试。\r\n", Restored);
      }
    } while (EFI_ERROR (Restored));
  }
  do {
    Restored = RestoreBrowser (Drivers);
    if (EFI_ERROR (Restored)) {
      if (!EFI_ERROR (Status)) Status = Restored;
      RetryRestore (L"Zedk 浏览器协议恢复失败：%r。按任意键重试。\r\n", Restored);
    }
  } while (EFI_ERROR (Restored));
  if (Hii) {
    do {
      Restored = RuntimeHiiStop ();
      if (EFI_ERROR (Restored)) {
        if (!EFI_ERROR (Status)) Status = Restored;
        RetryRestore (L"HII", Restored);
      }
    } while (EFI_ERROR (Restored));
  }
  if (Console) RuntimeConsoleStop ();
  if (Font) {
    do {
      Restored = RuntimeFontStop ();
      if (EFI_ERROR (Restored)) {
        if (!EFI_ERROR (Status)) Status = Restored;
        // The CJK font and width hook are already gone here.
        RetryRestore (L"Zedk font restore failed: %r. Press any key to retry.\r\n", Restored);
      }
    } while (EFI_ERROR (Restored));
  }
  if (EFI_ERROR (Status)) Print (L"Zedk failed: %r\r\n", Status);
  if (Preview && !EFI_ERROR (Status)) gRT->ResetSystem (EfiResetShutdown, EFI_SUCCESS, 0, NULL);
  return Status;
}
