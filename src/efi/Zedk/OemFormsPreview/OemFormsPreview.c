// Original IFR packages are replayed against simulated RAM; no OEM code is loaded.
#include <Uefi.h>
#include <Protocol/HiiDatabase.h>
#include <Protocol/HiiConfigAccess.h>
#include <Protocol/HiiConfigRouting.h>
#include <Protocol/FormBrowser2.h>
#include <Protocol/LoadedImage.h>
#include <Protocol/SimpleFileSystem.h>
#include <Library/UefiBootServicesTableLib.h>
#include <Library/UefiLib.h>
#include <Library/BaseLib.h>
#include <Library/BaseMemoryLib.h>
#include <Library/MemoryAllocationLib.h>
#include <Library/IoLib.h>

#pragma pack(1)
typedef struct { VENDOR_DEVICE_PATH Vendor; EFI_DEVICE_PATH_PROTOCOL End; } OEM_PATH;
#pragma pack()
typedef struct {
  EFI_HII_CONFIG_ACCESS_PROTOCOL Access;
  OEM_PATH Path;
  EFI_HANDLE Driver;
  EFI_HII_HANDLE Hii;
  BOOLEAN PathInstalled;
  BOOLEAN AccessInstalled;
  EFI_GUID ListGuid;
  EFI_GUID FormsetGuid;
  EFI_GUID VarstoreGuid;
  CONST CHAR16 *Name;
  UINT8 *Memory;
  UINTN MemorySize;
  UINTN Extracts;
  UINTN RejectedWrites;
  CHAR16 Header[256];
} OEM_MODULE;
STATIC EFI_HII_DATABASE_PROTOCOL *mDatabase;
STATIC EFI_HII_CONFIG_ROUTING_PROTOCOL *mRouting;
STATIC OEM_MODULE mModules[2];
STATIC UINT8 *mData;
STATIC UINT8 *mArrays[6];
STATIC CONST UINT32 mSizes[6] = { 30466, 78398, 1725, 17731, 44222, 1280 };

STATIC VOID Log(CONST CHAR8 *Text, UINTN Value) {
  CONST CHAR8 Hex[] = "0123456789ABCDEF";
  UINTN I;
  while (*Text != 0) { IoWrite8(0xE9, (UINT8)*Text++); }
  for (I = sizeof(Value) * 2; I != 0; I--) { IoWrite8(0xE9, Hex[(Value >> ((I - 1) * 4)) & 15]); }
  IoWrite8(0xE9, 10);
}
STATIC CHAR16 *Append(CHAR16 *Out, CONST CHAR16 *Text) {
  while (*Text != 0) { *Out++ = *Text++; }
  *Out = 0;
  return Out;
}
STATIC CHAR16 *Hex(CHAR16 *Out, UINTN Value, UINTN Digits) {
  CONST CHAR16 Table[] = L"0123456789abcdef";
  while (Digits != 0) { Digits--; *Out++ = Table[(Value >> (Digits * 4)) & 15]; }
  *Out = 0;
  return Out;
}
STATIC CHAR16 Lower(CHAR16 Ch) { return Ch >= L'A' && Ch <= L'Z' ? Ch + L'a' - L'A' : Ch; }
STATIC BOOLEAN MatchesHeader(CONST CHAR16 *Request, CONST CHAR16 *Header) {
  while (*Header != 0) { if (Lower(*Request++) != Lower(*Header++)) { return FALSE; } }
  return *Request == 0 || *Request == L'&';
}
STATIC BOOLEAN HasOffset(CONST CHAR16 *Text) {
  CONST CHAR16 *Key = L"&OFFSET=";
  UINTN I;
  for (; *Text != 0; Text++) {
    for (I = 0; Key[I] != 0 && Lower(Text[I]) == Lower(Key[I]); I++) {}
    if (Key[I] == 0) { return TRUE; }
  }
  return FALSE;
}
STATIC VOID MakeHeader(OEM_MODULE *Module) {
  CHAR16 *Out = Append(Module->Header, L"GUID=");
  UINTN I;
  CONST CHAR16 *Name;
  for (I = 0; I < sizeof(EFI_GUID); I++) { Out = Hex(Out, ((UINT8 *)&Module->VarstoreGuid)[I], 2); }
  Out = Append(Out, L"&NAME=");
  for (Name = Module->Name; *Name != 0; Name++) { Out = Hex(Out, *Name, 4); }
  Out = Append(Out, L"&PATH=");
  for (I = 0; I < sizeof(Module->Path); I++) { Out = Hex(Out, ((UINT8 *)&Module->Path)[I], 2); }
}
STATIC EFI_STATUS EFIAPI Extract(CONST EFI_HII_CONFIG_ACCESS_PROTOCOL *This, CONST EFI_STRING Request, EFI_STRING *Progress, EFI_STRING *Results) {
  OEM_MODULE *Module = (OEM_MODULE *)This;
  CHAR16 Full[512];
  CHAR16 *Out;
  EFI_STRING LocalProgress;
  EFI_STATUS Status;
  CONST CHAR16 *Base;
  if (This == NULL || Progress == NULL || Results == NULL) { return EFI_INVALID_PARAMETER; }
  *Results = NULL; *Progress = Request;
  if (Request != NULL && !MatchesHeader(Request, Module->Header)) { return EFI_NOT_FOUND; }
  Module->Extracts++;
  if (Request != NULL && HasOffset(Request)) {
    return mRouting->BlockToConfig(mRouting, Request, Module->Memory, Module->MemorySize, Results, Progress);
  }
  Base = Request == NULL ? Module->Header : Request;
  if (StrLen(Base) > 450) { return EFI_BAD_BUFFER_SIZE; }
  Out = Append(Full, Base); Out = Append(Out, L"&OFFSET=0&WIDTH=");
  Hex(Out, Module->MemorySize, 16);
  Status = mRouting->BlockToConfig(mRouting, Full, Module->Memory, Module->MemorySize, Results, &LocalProgress);
  *Progress = Request == NULL ? NULL : Request + (EFI_ERROR(Status) ? 0 : StrLen(Request));
  return Status;
}
STATIC EFI_STATUS EFIAPI Route(CONST EFI_HII_CONFIG_ACCESS_PROTOCOL *This, CONST EFI_STRING Configuration, EFI_STRING *Progress) {
  if (This == NULL || Configuration == NULL || Progress == NULL) { return EFI_INVALID_PARAMETER; }
  *Progress = Configuration; ((OEM_MODULE *)This)->RejectedWrites++;
  return EFI_ACCESS_DENIED;
}
STATIC EFI_STATUS EFIAPI Callback(CONST EFI_HII_CONFIG_ACCESS_PROTOCOL *This, EFI_BROWSER_ACTION Action, EFI_QUESTION_ID QuestionId, UINT8 Type, EFI_IFR_TYPE_VALUE *Value, EFI_BROWSER_ACTION_REQUEST *Request) {
  if (Request != NULL) { *Request = EFI_BROWSER_ACTION_REQUEST_NONE; }
  return EFI_UNSUPPORTED;
}
STATIC EFI_STATUS Register(OEM_MODULE *Module, UINTN Index) {
  EFI_STATUS Status;
  UINTN Size = sizeof(EFI_HII_PACKAGE_LIST_HEADER) + mSizes[Index] + mSizes[Index + 1] + 4;
  EFI_HII_PACKAGE_LIST_HEADER *List;
  UINT8 *Cursor;
  UINT32 End = 0xDF000004;
  Module->Access.ExtractConfig = Extract; Module->Access.RouteConfig = Route; Module->Access.Callback = Callback;
  Module->Path.Vendor.Header.Type = HARDWARE_DEVICE_PATH;
  Module->Path.Vendor.Header.SubType = HW_VENDOR_DP;
  Module->Path.Vendor.Header.Length[0] = sizeof(VENDOR_DEVICE_PATH);
  Module->Path.Vendor.Guid = Module->ListGuid;
  Module->Path.End.Type = END_DEVICE_PATH_TYPE; Module->Path.End.SubType = END_ENTIRE_DEVICE_PATH_SUBTYPE; Module->Path.End.Length[0] = 4;
  Status = gBS->InstallProtocolInterface(&Module->Driver, &gEfiDevicePathProtocolGuid, EFI_NATIVE_INTERFACE, &Module->Path);
  if (EFI_ERROR(Status)) { return Status; }
  Module->PathInstalled = TRUE;
  Status = gBS->InstallProtocolInterface(&Module->Driver, &gEfiHiiConfigAccessProtocolGuid, EFI_NATIVE_INTERFACE, &Module->Access);
  if (EFI_ERROR(Status)) { return Status; }
  Module->AccessInstalled = TRUE; MakeHeader(Module);
  List = AllocateZeroPool(Size);
  if (List == NULL) { return EFI_OUT_OF_RESOURCES; }
  List->PackageListGuid = Module->ListGuid; List->PackageLength = (UINT32)Size;
  Cursor = (UINT8 *)(List + 1); CopyMem(Cursor, mArrays[Index], mSizes[Index]); Cursor += mSizes[Index];
  CopyMem(Cursor, mArrays[Index + 1], mSizes[Index + 1]); Cursor += mSizes[Index + 1]; CopyMem(Cursor, &End, 4);
  Status = mDatabase->NewPackageList(mDatabase, List, Module->Driver, &Module->Hii);
  FreePool(List); return Status;
}
STATIC EFI_STATUS Unregister(OEM_MODULE *Module) {
  EFI_STATUS Result = EFI_SUCCESS;
  EFI_STATUS Status;
  if (Module->Hii != NULL) {
    Status = mDatabase->RemovePackageList(mDatabase, Module->Hii);
    if (!EFI_ERROR(Status) || Status == EFI_NOT_FOUND) { Module->Hii = NULL; } else { Result = Status; }
  }
  if (Module->AccessInstalled) {
    Status = gBS->UninstallProtocolInterface(Module->Driver, &gEfiHiiConfigAccessProtocolGuid, &Module->Access);
    if (!EFI_ERROR(Status) || Status == EFI_NOT_FOUND) { Module->AccessInstalled = FALSE; } else if (!EFI_ERROR(Result)) { Result = Status; }
  }
  if (Module->Hii == NULL && !Module->AccessInstalled && Module->PathInstalled) {
    Status = gBS->UninstallProtocolInterface(Module->Driver, &gEfiDevicePathProtocolGuid, &Module->Path);
    if (!EFI_ERROR(Status) || Status == EFI_NOT_FOUND) { Module->PathInstalled = FALSE; } else if (!EFI_ERROR(Result)) { Result = Status; }
  }
  if (Module->Hii == NULL && !Module->AccessInstalled && !Module->PathInstalled) { Module->Driver = NULL; }
  return Result;
}
STATIC EFI_STATUS LoadData(EFI_HANDLE Image) {
  EFI_LOADED_IMAGE_PROTOCOL *Loaded;
  EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *Fs;
  EFI_FILE_PROTOCOL *Root = NULL;
  EFI_FILE_PROTOCOL *File = NULL;
  EFI_STATUS Status;
  UINTN Size = 32;
  UINTN I;
  UINTN Offset = 32;
  UINTN Actual;
  for (I = 0; I < 6; I++) { Size += mSizes[I]; }
  Status = gBS->HandleProtocol(Image, &gEfiLoadedImageProtocolGuid, (VOID **)&Loaded);
  if (EFI_ERROR(Status)) { return Status; }
  Status = gBS->HandleProtocol(Loaded->DeviceHandle, &gEfiSimpleFileSystemProtocolGuid, (VOID **)&Fs);
  if (EFI_ERROR(Status)) { return Status; }
  Status = Fs->OpenVolume(Fs, &Root);
  if (EFI_ERROR(Status)) { return Status; }
  Status = Root->Open(Root, &File, L"\\oem-preview.bin", EFI_FILE_MODE_READ, 0);
  if (!EFI_ERROR(Status)) {
    mData = AllocatePool(Size + 1);
    if (mData == NULL) { Status = EFI_OUT_OF_RESOURCES; } else {
      Actual = Size + 1; Status = File->Read(File, &Actual, mData);
      if (!EFI_ERROR(Status) && (Actual != Size || CompareMem(mData, "ZEDKOEM1", 8) != 0)) { Status = EFI_COMPROMISED_DATA; }
      for (I = 0; !EFI_ERROR(Status) && I < 6; I++) {
        if (ReadUnaligned32((UINT32 *)(mData + 8 + I * 4)) != mSizes[I]) { Status = EFI_COMPROMISED_DATA; break; }
        mArrays[I] = mData + Offset; Offset += mSizes[I];
      }
    }
    File->Close(File);
  }
  Root->Close(Root); return Status;
}
STATIC EFI_STATUS PrepareConsole(VOID) {
  EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *Output = gST->ConOut;
  UINTN Best = 0;
  UINTN Area = 0;
  UINTN Columns;
  UINTN Rows;
  INT32 Mode;
  EFI_STATUS Status;
  if (Output == NULL || Output->Mode == NULL) { return EFI_UNSUPPORTED; }
  for (Mode = 0; Mode < Output->Mode->MaxMode; Mode++) {
    Status = Output->QueryMode(Output, (UINTN)Mode, &Columns, &Rows);
    if (!EFI_ERROR(Status) && Columns != 0 && Rows <= MAX_UINTN / Columns && Columns * Rows > Area) {
      Best = (UINTN)Mode; Area = Columns * Rows;
    }
  }
  if (Area == 0) { return EFI_UNSUPPORTED; }
  Status = Output->SetMode(Output, Best);
  return EFI_ERROR(Status) ? Status : Output->ClearScreen(Output);
}
EFI_STATUS EFIAPI UefiMain(EFI_HANDLE Image, EFI_SYSTEM_TABLE *SystemTable) {
  EFI_STATUS Status;
  EFI_STATUS Cleanup;
  EFI_FORM_BROWSER2_PROTOCOL *Browser;
  EFI_BROWSER_ACTION_REQUEST Request;
  EFI_GUID Formsets[2] = { {0xb04535e3,0x3004,0x4946,{0x9e,0xb7,0x14,0x94,0x28,0x98,0x30,0x53}}, {0xb863b959,0x0ec6,0x4033,{0x99,0xc1,0x8f,0xd8,0x9f,0x04,0x02,0x22}} };
  EFI_GUID Stores[2] = { {0x3a997502,0x647a,0x4c82,{0x99,0x8e,0x52,0xef,0x94,0x86,0xa2,0x47}}, {0xa339d746,0xf678,0x49b3,{0x9f,0xc7,0x54,0xce,0x0f,0x9d,0xf2,0x26}} };
  UINTN I;
  BOOLEAN Retained = FALSE;
  Log("ORIGINAL_IFR_SIMULATED_MEMORY_READ_ONLY=", 1);
  Status = LoadData(Image);
  if (EFI_ERROR(Status)) { goto Done; }
  Status = PrepareConsole();
  if (EFI_ERROR(Status)) { goto Done; }
  Status = gBS->LocateProtocol(&gEfiHiiDatabaseProtocolGuid, NULL, (VOID **)&mDatabase);
  if (EFI_ERROR(Status)) { goto Done; }
  Status = gBS->LocateProtocol(&gEfiHiiConfigRoutingProtocolGuid, NULL, (VOID **)&mRouting);
  if (EFI_ERROR(Status)) { goto Done; }
  Status = gBS->LocateProtocol(&gEfiFormBrowser2ProtocolGuid, NULL, (VOID **)&Browser);
  if (EFI_ERROR(Status)) { goto Done; }
  for (I = 0; I < 2; I++) {
    OEM_MODULE *Module = &mModules[I];
    EFI_GUID Guid = {0x76b1c362,0x5a75,0x498f,{0xa9,0xea,0x1b,0x86,0x55,0x42,0x26,(UINT8)I}};
    Module->ListGuid = Guid; Module->FormsetGuid = Formsets[I]; Module->VarstoreGuid = Stores[I];
    Module->Name = I == 0 ? L"AmdSetup" : L"AMD_PBS_SETUP"; Module->Memory = mArrays[I * 3 + 2]; Module->MemorySize = mSizes[I * 3 + 2];
    Status = Register(Module, I * 3); Log(I == 0 ? "REGISTER_CBS=" : "REGISTER_PBS=", Status);
    if (EFI_ERROR(Status)) { goto Done; }
  }
  for (I = 0; I < 2; I++) {
    OEM_MODULE *Module = &mModules[I]; Request = EFI_BROWSER_ACTION_REQUEST_NONE;
    Status = Browser->SendForm(Browser, &Module->Hii, 1, &Module->FormsetGuid, I == 0 ? 0x7000 : 11, NULL, &Request);
    Log(I == 0 ? "SEND_FORM_CBS_STATUS=" : "SEND_FORM_PBS_STATUS=", Status);
    Log("EXTRACTS=", Module->Extracts); Log("REJECTED_WRITES=", Module->RejectedWrites);
    if (EFI_ERROR(Status)) { break; }
  }
Done:
  // Never return while a published protocol still points into this application's code.
  do {
    Retained = FALSE;
    for (I = 0; I < 2; I++) {
      Cleanup = Unregister(&mModules[I]);
      if (!EFI_ERROR(Status) && EFI_ERROR(Cleanup)) { Status = Cleanup; }
      if (mModules[I].Driver != NULL) { Retained = TRUE; }
    }
    if (Retained) {
      UINTN KeyIndex;
      EFI_INPUT_KEY Key;
      Print(L"只读预览恢复失败，请按任意键重试。\r\n");
      gBS->WaitForEvent(1, &gST->ConIn->WaitForKey, &KeyIndex);
      gST->ConIn->ReadKeyStroke(gST->ConIn, &Key);
    }
  } while (Retained);
  Log("FINAL_STATUS=", Status);
  if (mData != NULL) { FreePool(mData); }
  return Status;
}
