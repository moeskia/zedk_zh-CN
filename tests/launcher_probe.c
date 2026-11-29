#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#undef NULL
#include "../src/efi/Zedk/ZedkLauncher/ZedkLauncher.c"

EFI_BOOT_SERVICES *gBS;
EFI_RUNTIME_SERVICES *gRT;
EFI_SYSTEM_TABLE *gST;
EFI_GUID gZedkSessionProtocolGuid = ZEDK_SESSION_PROTOCOL_GUID;
EFI_GUID gEfiLoadedImageProtocolGuid = {10};
EFI_GUID gEfiSimpleFileSystemProtocolGuid = {11};
EFI_GUID gEfiFormBrowser2ProtocolGuid = {1};
EFI_GUID gEdkiiFormBrowserExProtocolGuid = {2};
EFI_GUID gEdkiiFormBrowserEx2ProtocolGuid = {5};
EFI_GUID gEfiHiiPopupProtocolGuid = {3};
EFI_GUID gEdkiiFormDisplayEngineProtocolGuid = {4};
CONST UINT8 g_simple_font_pkg[] = {8, 0, 0, 7, 0, 0, 0, 0};
CONST UINT32 g_simple_font_pkg_len = 8;

typedef struct { EFI_HANDLE Handle; EFI_GUID *Guid; VOID *Interface; BOOLEAN Active; } FIXTURE;
static FIXTURE mFixture[8];
static EFI_HANDLE mAnchors[8];
static UINTN mAnchorCount, mInvalidHandleInstalls;
static EFI_HANDLE mFailAnchorInstall, mFailAnchorUninstall;
static UINTN mCount, mAllocations, mFrees, mAllocationCalls, mFailAllocation;
static VOID *mFailUninstall, *mFailInstall;
static UINTN mUnloadCalls, mRetries, mConsoleCalls, mConsoleStops, mFontStops, mHiiStops;
static BOOLEAN mFailSession, mSessionPublished, mFailConsole, mFailHiiStop, mFailFontStop;
static BOOLEAN mFailDriver;
static EFI_LOADED_IMAGE_PROTOCOL mLoaded;
static EFI_FILE_PROTOCOL mRoot;
static EFI_SIMPLE_FILE_SYSTEM_PROTOCOL mFs;
static EFI_SIMPLE_TEXT_INPUT_PROTOCOL mInput;
static EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL mOutput, mError;
static EFI_SYSTEM_TABLE mSystem;
static EFI_BOOT_SERVICES mServices;
static UINTN mLastPath;

VOID *EFIAPI AllocateZeroPool (UINTN Size)
{
  mAllocationCalls++;
  if (mFailAllocation == mAllocationCalls) return NULL;
  VOID *Buffer = calloc (1, Size);
  if (Buffer) mAllocations++;
  return Buffer;
}

VOID EFIAPI FreePool (VOID *Buffer) { assert (Buffer); free (Buffer); mFrees++; }
UINTN EFIAPI StrSize (CONST CHAR16 *String) { UINTN Count = 0; while (String[Count]) Count++; return (Count + 1) * 2; }
UINTN EFIAPI Print (CONST CHAR16 *Format, ...) { (VOID)Format; return 0; }

EFI_DEVICE_PATH_PROTOCOL *EFIAPI FileDevicePath (EFI_HANDLE Device, CONST CHAR16 *Name)
{
  (VOID)Device;
  mLastPath = Name[1] == L'D' ? 1 : Name[1] == L'S' ? (Name[2] == L'e' ? 2 : 4) : 3;
  return AllocateZeroPool (sizeof (EFI_DEVICE_PATH_PROTOCOL));
}

static VOID Add (UINTN Index, VOID *Interface)
{
  mFixture[Index].Handle = &mFixture[Index]; mFixture[Index].Guid = &gEfiFormBrowser2ProtocolGuid;
  mFixture[Index].Interface = Interface; mFixture[Index].Active = TRUE;
  if (mCount <= Index) mCount = Index + 1;
}

static BOOLEAN HandleLive (EFI_HANDLE Handle)
{
  for (UINTN Index = 0; Index < mCount; Index++)
    if (mFixture[Index].Active && mFixture[Index].Handle == Handle) return TRUE;
  for (UINTN Index = 0; Index < ARRAY_SIZE (mAnchors); Index++)
    if (mAnchors[Index] == Handle) return TRUE;
  return FALSE;
}

static EFI_STATUS EFIAPI LocateHandles (EFI_LOCATE_SEARCH_TYPE Type, EFI_GUID *Guid, VOID *Key, UINTN *Count, EFI_HANDLE **Handles)
{
  (VOID)Type; (VOID)Key; *Count = 0;
  for (UINTN Index = 0; Index < mCount; Index++) if (mFixture[Index].Active && mFixture[Index].Guid == Guid) (*Count)++;
  if (!*Count) return EFI_NOT_FOUND;
  *Handles = AllocateZeroPool (*Count * sizeof (**Handles));
  if (!*Handles) return EFI_OUT_OF_RESOURCES;
  UINTN Position = 0;
  for (UINTN Index = 0; Index < mCount; Index++) if (mFixture[Index].Active && mFixture[Index].Guid == Guid) (*Handles)[Position++] = mFixture[Index].Handle;
  return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI HandleProtocol (EFI_HANDLE Handle, EFI_GUID *Guid, VOID **Interface)
{
  if (Guid == &gEfiLoadedImageProtocolGuid) { *Interface = &mLoaded; return EFI_SUCCESS; }
  if (Guid == &gEfiSimpleFileSystemProtocolGuid) { *Interface = &mFs; return EFI_SUCCESS; }
  for (UINTN Index = 0; Index < mCount; Index++) if (mFixture[Index].Active && mFixture[Index].Handle == Handle && mFixture[Index].Guid == Guid) {
    *Interface = mFixture[Index].Interface; return EFI_SUCCESS;
  }
  return EFI_NOT_FOUND;
}

static EFI_STATUS EFIAPI Uninstall (EFI_HANDLE Handle, EFI_GUID *Guid, VOID *Interface)
{
  if (Guid == &gZedkSessionProtocolGuid) {
    if (mFailSession) { mFailSession = FALSE; return EFI_ACCESS_DENIED; }
    mSessionPublished = FALSE; return EFI_SUCCESS;
  }
  if (Guid == &mBrowserHandleAnchorGuid) {
    assert (Interface == &mSession);
    if (Handle == mFailAnchorUninstall) { mFailAnchorUninstall = NULL; return EFI_ACCESS_DENIED; }
    for (UINTN Index = 0; Index < ARRAY_SIZE (mAnchors); Index++) {
      if (mAnchors[Index] != Handle) continue;
      mAnchors[Index] = NULL; mAnchorCount--; return EFI_SUCCESS;
    }
    return EFI_NOT_FOUND;
  }
  if (Interface == mFailUninstall) { mFailUninstall = NULL; return EFI_ACCESS_DENIED; }
  for (UINTN Index = 0; Index < mCount; Index++) if (mFixture[Index].Active && mFixture[Index].Handle == Handle && mFixture[Index].Guid == Guid && mFixture[Index].Interface == Interface) {
    mFixture[Index].Active = FALSE; return EFI_SUCCESS;
  }
  return EFI_NOT_FOUND;
}

static EFI_STATUS EFIAPI Install (EFI_HANDLE *Handle, EFI_GUID *Guid, EFI_INTERFACE_TYPE Type, VOID *Interface)
{
  (VOID)Type;
  if (Guid == &gZedkSessionProtocolGuid) { *Handle = (EFI_HANDLE)77; mSessionPublished = TRUE; return EFI_SUCCESS; }
  if (!*Handle || !HandleLive (*Handle)) { mInvalidHandleInstalls++; return EFI_INVALID_PARAMETER; }
  if (Guid == &mBrowserHandleAnchorGuid) {
    assert (Interface == &mSession);
    if (*Handle == mFailAnchorInstall) { mFailAnchorInstall = NULL; return EFI_OUT_OF_RESOURCES; }
    for (UINTN Index = 0; Index < ARRAY_SIZE (mAnchors); Index++)
      if (mAnchors[Index] == *Handle) return EFI_INVALID_PARAMETER;
    for (UINTN Index = 0; Index < ARRAY_SIZE (mAnchors); Index++) {
      if (mAnchors[Index]) continue;
      mAnchors[Index] = *Handle; mAnchorCount++; return EFI_SUCCESS;
    }
    return EFI_OUT_OF_RESOURCES;
  }
  if (Interface == mFailInstall) { mFailInstall = NULL; return EFI_DEVICE_ERROR; }
  for (UINTN Index = 0; Index < mCount; Index++) if (mFixture[Index].Handle == *Handle && mFixture[Index].Guid == Guid) {
    mFixture[Index].Interface = Interface; mFixture[Index].Active = TRUE; return EFI_SUCCESS;
  }
  return EFI_NOT_FOUND;
}

static EFI_STATUS EFIAPI LocateProtocol (EFI_GUID *Guid, VOID *Key, VOID **Interface)
{ (VOID)Guid; (VOID)Key; (VOID)Interface; return EFI_NOT_FOUND; }
static EFI_STATUS EFIAPI Load (BOOLEAN Boot, EFI_HANDLE Parent, EFI_DEVICE_PATH_PROTOCOL *Path, VOID *Buffer, UINTN Size, EFI_HANDLE *Image)
{ (VOID)Boot; (VOID)Parent; (VOID)Path; (VOID)Buffer; (VOID)Size; *Image = (EFI_HANDLE)44; return EFI_SUCCESS; }
static EFI_STATUS EFIAPI Start (EFI_HANDLE Image, UINTN *Size, CHAR16 **Data)
{
  (VOID)Image; (VOID)Size; (VOID)Data;
  if (mLastPath == 1) Add (2, (VOID *)103);
  if (mLastPath == 2) Add (3, (VOID *)104);
  if (mLastPath == 3) mSession.Action = ZedkSessionContinue;
  return mFailDriver ? EFI_DEVICE_ERROR : EFI_SUCCESS;
}
static EFI_STATUS EFIAPI Unload (EFI_HANDLE Image) { (VOID)Image; mUnloadCalls++; return EFI_SUCCESS; }
static EFI_STATUS EFIAPI OpenVolume (EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *Fs, EFI_FILE_PROTOCOL **Root)
{ (VOID)Fs; *Root = &mRoot; return EFI_SUCCESS; }
static EFI_STATUS EFIAPI Open (EFI_FILE_PROTOCOL *Root, EFI_FILE_PROTOCOL **File, CHAR16 *Name, UINT64 Mode, UINT64 Attributes)
{ (VOID)Root; (VOID)File; (VOID)Name; (VOID)Mode; (VOID)Attributes; return EFI_NOT_FOUND; }
static EFI_STATUS EFIAPI Close (EFI_FILE_PROTOCOL *Root) { (VOID)Root; return EFI_SUCCESS; }
static EFI_STATUS EFIAPI Wait (UINTN Count, EFI_EVENT *Events, UINTN *Index)
{ (VOID)Count; (VOID)Events; *Index = 0; mRetries++; return EFI_SUCCESS; }
static EFI_STATUS EFIAPI ReadKey (EFI_SIMPLE_TEXT_INPUT_PROTOCOL *Input, EFI_INPUT_KEY *Key)
{ (VOID)Input; memset (Key, 0, sizeof (*Key)); return EFI_SUCCESS; }

EFI_STATUS RuntimeFontStart (EFI_BOOT_SERVICES *Bs, CONST UINT8 *Data, UINTN Length)
{ (VOID)Bs; (VOID)Data; (VOID)Length; return EFI_SUCCESS; }
EFI_STATUS RuntimeFontStop (VOID)
{ mFontStops++; if (mFailFontStop) { mFailFontStop = FALSE; return EFI_DEVICE_ERROR; } return EFI_SUCCESS; }
EFI_STATUS RuntimeHiiStart (EFI_BOOT_SERVICES *Bs) { (VOID)Bs; return EFI_SUCCESS; }
EFI_STATUS RuntimeHiiStop (VOID)
{ mHiiStops++; if (mFailHiiStop) { mFailHiiStop = FALSE; return EFI_OUT_OF_RESOURCES; } return EFI_SUCCESS; }
EFI_STATUS RuntimeConsoleStart (EFI_BOOT_SERVICES *Bs, EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *Output)
{ (VOID)Bs; (VOID)Output; mConsoleCalls++; return mFailConsole && mConsoleCalls == 2 ? EFI_DEVICE_ERROR : EFI_SUCCESS; }
VOID RuntimeConsoleStop (VOID) { mConsoleStops++; }

static VOID Reset (VOID)
{
  assert (!mProtocols && !mInstalled && !mAnchorCount && mAllocations == mFrees);
  memset (mFixture, 0, sizeof (mFixture)); mCount = 0; mCaptured = FALSE;
  memset (mAnchors, 0, sizeof (mAnchors)); mInvalidHandleInstalls = 0;
  mFailAnchorInstall = mFailAnchorUninstall = NULL;
  mFailAllocation = 0; mFailUninstall = mFailInstall = NULL;
  mFailSession = mFailConsole = mFailHiiStop = mFailFontStop = mFailDriver = FALSE;
  mSessionPublished = FALSE; mRetries = mConsoleCalls = mConsoleStops = mFontStops = mHiiStops = 0;
  Add (0, (VOID *)101); Add (1, (VOID *)102);
}

int main (void)
{
  gBS = &mServices; gST = &mSystem;
  mServices.LocateHandleBuffer = LocateHandles; mServices.HandleProtocol = HandleProtocol;
  mServices.UninstallProtocolInterface = Uninstall; mServices.InstallProtocolInterface = Install;
  mServices.LocateProtocol = LocateProtocol; mServices.LoadImage = Load; mServices.StartImage = Start; mServices.UnloadImage = Unload;
  mServices.WaitForEvent = Wait; mFs.OpenVolume = OpenVolume; mRoot.Open = Open; mRoot.Close = Close;
  mInput.ReadKeyStroke = ReadKey; mSystem.ConIn = &mInput; mSystem.ConOut = &mOutput; mSystem.StdErr = &mError;
  Reset ();
  EFI_HANDLE Destroyed = mFixture[0].Handle;
  assert (Uninstall (Destroyed, mFixture[0].Guid, mFixture[0].Interface) == EFI_SUCCESS);
  assert (Install (&Destroyed, mFixture[0].Guid, EFI_NATIVE_INTERFACE, mFixture[0].Interface) == EFI_INVALID_PARAMETER);
  assert (mInvalidHandleInstalls == 1);
  Reset ();
  EFI_HANDLE Original = mFixture[0].Handle;
  mFixture[1].Handle = Original; mFixture[1].Guid = &gEdkiiFormBrowserExProtocolGuid;
  assert (BackupBrowser () == EFI_SUCCESS && mAnchorCount == 1);
  assert (!mFixture[0].Active && !mFixture[1].Active && HandleLive (Original));
  assert (RestoreBrowser (FALSE) == EFI_SUCCESS && !mAnchorCount && !mProtocols);
  assert (mFixture[0].Active && mFixture[1].Active && mFixture[0].Handle == Original && mFixture[1].Handle == Original);
  assert (!mInvalidHandleInstalls);
  Reset ();
  mFailAnchorInstall = mFixture[0].Handle;
  assert (BackupBrowser () == EFI_OUT_OF_RESOURCES && mAnchorCount == 1);
  assert (mFixture[0].Active && mFixture[1].Active);
  assert (RestoreBrowser (FALSE) == EFI_SUCCESS && !mAnchorCount && !mProtocols);
  Reset ();
  assert (BackupBrowser () == EFI_SUCCESS && mAnchorCount == 2);
  mFailAnchorUninstall = mFixture[0].Handle;
  assert (RestoreBrowser (FALSE) == EFI_ACCESS_DENIED && mAnchorCount == 1 && mProtocols);
  assert (mFixture[0].Active && mFixture[1].Active);
  assert (RestoreBrowser (FALSE) == EFI_SUCCESS && !mAnchorCount && !mProtocols);
  assert (!mInvalidHandleInstalls);
  Reset ();
  mFailAllocation = mAllocationCalls + 2;
  assert (BackupBrowser () == EFI_OUT_OF_RESOURCES);
  assert (mFixture[0].Active && mFixture[1].Active);
  assert (RestoreBrowser (FALSE) == EFI_SUCCESS);
  Reset ();
  mFailUninstall = (VOID *)101;
  assert (BackupBrowser () == EFI_ACCESS_DENIED);
  assert (mFixture[0].Active && !mFixture[1].Active);
  assert (RestoreBrowser (FALSE) == EFI_SUCCESS && mFixture[0].Active && mFixture[1].Active);
  Reset ();
  assert (BackupBrowser () == EFI_SUCCESS);
  Add (2, (VOID *)103); Add (3, (VOID *)104);
  assert (CaptureBrowser () == EFI_SUCCESS);
  mFailUninstall = (VOID *)103;
  assert (RestoreBrowser (TRUE) == EFI_ACCESS_DENIED && mInstalled && mProtocols);
  assert (!mFixture[0].Active && !mFixture[1].Active && mFixture[2].Active && !mFixture[3].Active);
  mFailInstall = (VOID *)101;
  assert (RestoreBrowser (TRUE) == EFI_DEVICE_ERROR && !mInstalled && mProtocols);
  assert (!mFixture[0].Active && mFixture[1].Active);
  assert (RestoreBrowser (TRUE) == EFI_SUCCESS && !mProtocols && mFixture[0].Active);
  Reset ();
  mFailDriver = TRUE; mUnloadCalls = 0;
  assert (StartFile (L"\\DisplayEngine.efi", NULL, TRUE) == EFI_DEVICE_ERROR && mUnloadCalls == 0);
  assert (StartFile (L"\\UiApp.efi", NULL, FALSE) == EFI_DEVICE_ERROR && mUnloadCalls == 1);
  Reset ();
  mFailSession = TRUE; mFailHiiStop = TRUE; mFailFontStop = TRUE;
  assert (UefiMain ((EFI_HANDLE)9, &mSystem) == EFI_ACCESS_DENIED);
  assert (!mSessionPublished && !mSession.Active && mRetries == 3);
  assert (mHiiStops == 2 && mFontStops == 2 && mConsoleStops == 1);
  assert (mFixture[0].Active && mFixture[1].Active && !mFixture[2].Active && !mFixture[3].Active);
  Reset ();
  mFailConsole = TRUE;
  assert (UefiMain ((EFI_HANDLE)9, &mSystem) == EFI_DEVICE_ERROR);
  assert (mConsoleCalls == 2 && mConsoleStops == 1 && mFontStops == 1 && mHiiStops == 0);
  assert (!mSessionPublished && mAllocations == mFrees);
  puts ("LAUNCHER ALL PASS");
  return 0;
}
