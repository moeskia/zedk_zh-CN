#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#undef NULL
#include "../src/efi/Zedk/OemFormsPreview/OemFormsPreview.c"

EFI_BOOT_SERVICES *gBS;
EFI_SYSTEM_TABLE *gST;
EFI_GUID gEfiHiiDatabaseProtocolGuid = {1};
EFI_GUID gEfiHiiConfigRoutingProtocolGuid = {2};
EFI_GUID gEfiFormBrowser2ProtocolGuid = {3};
EFI_GUID gEfiHiiConfigAccessProtocolGuid = {4};
EFI_GUID gEfiDevicePathProtocolGuid = {5};
EFI_GUID gEfiLoadedImageProtocolGuid = {6};
EFI_GUID gEfiSimpleFileSystemProtocolGuid = {7};

static EFI_BOOT_SERVICES Services;
static EFI_SYSTEM_TABLE System;
static EFI_HII_DATABASE_PROTOCOL Database;
static EFI_HII_CONFIG_ROUTING_PROTOCOL Routing;
static EFI_FORM_BROWSER2_PROTOCOL Browser;
static EFI_LOADED_IMAGE_PROTOCOL Loaded;
static EFI_SIMPLE_FILE_SYSTEM_PROTOCOL FileSystem;
static EFI_FILE_PROTOCOL RootFile, DataFile;
static EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL Console;
static EFI_SIMPLE_TEXT_INPUT_PROTOCOL Input;
static EFI_SIMPLE_TEXT_OUTPUT_MODE ConsoleMode;
static const EFI_HANDLE ImageHandle = (EFI_HANDLE)(UINTN)0x111;
static const EFI_HANDLE DeviceHandle = (EFI_HANDLE)(UINTN)0x222;
static const EFI_HANDLE DriverHandle = (EFI_HANDLE)(UINTN)0x333;
static const EFI_HII_HANDLE HiiHandle = (EFI_HII_HANDLE)(UINTN)0x444;
static UINTN Allocations, Frees, Installs, FailInstall, Removes, Uninstalls;
static UINTN PackageSize, Blocks, RootCloses, FileCloses, Queries, SetModes, Clears, SelectedMode;
static UINTN Waits, Reads, Sends, Locates;
static UINT8 PackageCopy[120000];
static EFI_STATUS AllocationStatus, PackageStatus, RemoveStatus, AccessStatus, PathStatus, BlockStatus;
static EFI_STATUS HandleStatus, FsStatus, OpenStatus, ReadStatus, QueryStatus[5], SetModeStatus, ClearStatus, SendStatus;
static UINTN Dimensions[5][2];
static CHAR8 RemovalOrder[64];
static UINTN OrderLength;
static const CHAR16 *ExpectedRequest, *DirectRequest;
static OEM_MODULE *ExpectedModule;
static UINT8 *FileData;
static UINTN FileBytes;

static int SameText(const CHAR16 *left, const CHAR16 *right) {
  while (*left && *left == *right) { left++; right++; }
  return *left == *right;
}
static int SameGuid(const EFI_GUID *left, const EFI_GUID *right) { return memcmp(left, right, sizeof(*left)) == 0; }

VOID *EFIAPI AllocatePool(UINTN size) {
  UINTN *base;
  if (EFI_ERROR(AllocationStatus)) { return NULL; }
  base = malloc(16 + size + 16);
  assert(base != NULL);
  base[0] = size; base[1] = 0x12345678;
  memset((UINT8 *)base + 16 + size, 0xa5, 16);
  Allocations++;
  return (UINT8 *)base + 16;
}
VOID *EFIAPI AllocateZeroPool(UINTN size) {
  VOID *buffer = AllocatePool(size);
  if (buffer != NULL) { memset(buffer, 0, size); }
  return buffer;
}
VOID EFIAPI FreePool(VOID *buffer) {
  UINTN *base = (UINTN *)((UINT8 *)buffer - 16);
  assert(buffer != NULL && base[1] == 0x12345678);
  for (UINTN i = 0; i < 16; i++) { assert(((UINT8 *)buffer)[base[0] + i] == 0xa5); }
  free(base); Frees++;
}
VOID *EFIAPI CopyMem(VOID *to, CONST VOID *from, UINTN size) { return memmove(to, from, size); }
INTN EFIAPI CompareMem(CONST VOID *left, CONST VOID *right, UINTN size) { return memcmp(left, right, size); }
UINTN EFIAPI StrLen(CONST CHAR16 *text) { UINTN size = 0; while (text[size]) { size++; } return size; }
UINT32 EFIAPI ReadUnaligned32(CONST VOID *source) { UINT32 value; memcpy(&value, source, sizeof(value)); return value; }
UINT8 EFIAPI IoWrite8(UINTN port, UINT8 value) { assert(port == 0xe9); return value; }
UINTN EFIAPI Print(CONST CHAR16 *format, ...) { assert(format != NULL); return 0; }

static EFI_STATUS EFIAPI Install(EFI_HANDLE *handle, EFI_GUID *guid, EFI_INTERFACE_TYPE type, VOID *interface) {
  assert(type == EFI_NATIVE_INTERFACE && interface != NULL);
  assert(SameGuid(guid, &gEfiDevicePathProtocolGuid) || SameGuid(guid, &gEfiHiiConfigAccessProtocolGuid));
  Installs++;
  if (Installs == FailInstall) { return EFI_DEVICE_ERROR; }
  if (*handle == NULL) { *handle = DriverHandle; }
  return EFI_SUCCESS;
}
static EFI_STATUS EFIAPI Uninstall(EFI_HANDLE handle, EFI_GUID *guid, VOID *interface) {
  BOOLEAN access = SameGuid(guid, &gEfiHiiConfigAccessProtocolGuid);
  assert(handle == DriverHandle && interface != NULL);
  assert(access || SameGuid(guid, &gEfiDevicePathProtocolGuid));
  Uninstalls++; RemovalOrder[OrderLength++] = access ? 'A' : 'P';
  return access ? AccessStatus : PathStatus;
}
static EFI_STATUS EFIAPI NewPackage(CONST EFI_HII_DATABASE_PROTOCOL *self, CONST EFI_HII_PACKAGE_LIST_HEADER *list, EFI_HANDLE driver, EFI_HII_HANDLE *hii) {
  assert(self == &Database && driver == DriverHandle && list != NULL && hii != NULL);
  PackageSize = list->PackageLength;
  assert(PackageSize <= sizeof(PackageCopy));
  memcpy(PackageCopy, list, PackageSize);
  if (EFI_ERROR(PackageStatus)) { return PackageStatus; }
  *hii = HiiHandle; return EFI_SUCCESS;
}
static EFI_STATUS EFIAPI RemovePackage(CONST EFI_HII_DATABASE_PROTOCOL *self, EFI_HII_HANDLE hii) {
  assert(self == &Database && hii == HiiHandle);
  Removes++; RemovalOrder[OrderLength++] = 'H';
  return RemoveStatus;
}
static EFI_STATUS EFIAPI Block(CONST EFI_HII_CONFIG_ROUTING_PROTOCOL *self, CONST EFI_STRING request, CONST UINT8 *memory, CONST UINTN size, EFI_STRING *results, EFI_STRING *progress) {
  assert(self == &Routing && SameText(request, ExpectedRequest));
  assert(memory == ExpectedModule->Memory && size == ExpectedModule->MemorySize);
  if (DirectRequest != NULL) { assert(request == DirectRequest); }
  Blocks++; *progress = request + 5;
  if (EFI_ERROR(BlockStatus)) { return BlockStatus; }
  *results = AllocatePool(12); assert(*results != NULL); memcpy(*results, L"VALUE", 12);
  return EFI_SUCCESS;
}
static EFI_STATUS EFIAPI Handle(EFI_HANDLE handle, EFI_GUID *guid, VOID **protocol) {
  if (EFI_ERROR(HandleStatus)) { return HandleStatus; }
  if (SameGuid(guid, &gEfiLoadedImageProtocolGuid)) { assert(handle == ImageHandle); *protocol = &Loaded; }
  else { assert(handle == DeviceHandle && SameGuid(guid, &gEfiSimpleFileSystemProtocolGuid)); *protocol = &FileSystem; }
  return EFI_SUCCESS;
}
static EFI_STATUS EFIAPI OpenVolume(EFI_SIMPLE_FILE_SYSTEM_PROTOCOL *self, EFI_FILE_PROTOCOL **root) {
  assert(self == &FileSystem);
  if (EFI_ERROR(FsStatus)) { return FsStatus; }
  *root = &RootFile; return EFI_SUCCESS;
}
static EFI_STATUS EFIAPI FileOpen(EFI_FILE_PROTOCOL *self, EFI_FILE_PROTOCOL **file, CHAR16 *name, UINT64 mode, UINT64 attributes) {
  assert(self == &RootFile && SameText(name, L"\\oem-preview.bin") && mode == EFI_FILE_MODE_READ && attributes == 0);
  if (EFI_ERROR(OpenStatus)) { return OpenStatus; }
  *file = &DataFile; return EFI_SUCCESS;
}
static EFI_STATUS EFIAPI FileRead(EFI_FILE_PROTOCOL *self, UINTN *bytes, VOID *buffer) {
  assert(self == &DataFile && bytes != NULL && buffer != NULL);
  if (EFI_ERROR(ReadStatus)) { return ReadStatus; }
  if (*bytes > FileBytes) { *bytes = FileBytes; }
  memcpy(buffer, FileData, *bytes); return EFI_SUCCESS;
}
static EFI_STATUS EFIAPI FileClose(EFI_FILE_PROTOCOL *self) {
  if (self == &RootFile) { RootCloses++; } else { assert(self == &DataFile); FileCloses++; }
  return EFI_SUCCESS;
}
static EFI_STATUS EFIAPI Locate(EFI_GUID *guid, VOID *registration, VOID **protocol) {
  assert(registration == NULL); Locates++;
  if (SameGuid(guid, &gEfiHiiDatabaseProtocolGuid)) { *protocol = &Database; }
  else if (SameGuid(guid, &gEfiHiiConfigRoutingProtocolGuid)) { *protocol = &Routing; }
  else { assert(SameGuid(guid, &gEfiFormBrowser2ProtocolGuid)); *protocol = &Browser; }
  return EFI_SUCCESS;
}
static EFI_STATUS EFIAPI Send(CONST EFI_FORM_BROWSER2_PROTOCOL *self, EFI_HII_HANDLE *handles, UINTN count, EFI_GUID *formset, EFI_FORM_ID form, CONST EFI_SCREEN_DESCRIPTOR *screen, EFI_BROWSER_ACTION_REQUEST *request) {
  assert(self == &Browser && handles != NULL && *handles == HiiHandle && count == 1 && formset != NULL && screen == NULL);
  assert(form == (Sends == 0 ? 0x7000 : 11)); Sends++; *request = EFI_BROWSER_ACTION_REQUEST_NONE;
  return SendStatus;
}
static EFI_STATUS EFIAPI Query(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *self, UINTN mode, UINTN *columns, UINTN *rows) {
  assert(self == &Console && mode < 5); Queries++;
  *columns = Dimensions[mode][0]; *rows = Dimensions[mode][1]; return QueryStatus[mode];
}
static EFI_STATUS EFIAPI Set(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *self, UINTN mode) {
  assert(self == &Console); SetModes++; SelectedMode = mode; return SetModeStatus;
}
static EFI_STATUS EFIAPI Clear(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *self) {
  assert(self == &Console && SetModes == 1); Clears++; return ClearStatus;
}
static EFI_STATUS EFIAPI Wait(UINTN count, EFI_EVENT *events, UINTN *index) {
  assert(count == 1 && events == &Input.WaitForKey);
  assert(mData != NULL && Allocations > Frees && mModules[0].Driver != NULL);
  Waits++; *index = 0;
  RemoveStatus = AccessStatus = PathStatus = EFI_SUCCESS;
  return EFI_SUCCESS;
}
static EFI_STATUS EFIAPI Key(EFI_SIMPLE_TEXT_INPUT_PROTOCOL *self, EFI_INPUT_KEY *key) {
  assert(self == &Input); Reads++; key->ScanCode = 0; key->UnicodeChar = L' '; return EFI_SUCCESS;
}

static void Reset(void) {
  assert(Allocations == Frees);
  free(FileData); FileData = NULL;
  memset(&Services, 0, sizeof(Services)); memset(&System, 0, sizeof(System));
  memset(&Database, 0, sizeof(Database)); memset(&Routing, 0, sizeof(Routing)); memset(&Browser, 0, sizeof(Browser));
  memset(&Loaded, 0, sizeof(Loaded)); memset(&FileSystem, 0, sizeof(FileSystem));
  memset(&RootFile, 0, sizeof(RootFile)); memset(&DataFile, 0, sizeof(DataFile));
  memset(&Console, 0, sizeof(Console)); memset(&Input, 0, sizeof(Input)); memset(&ConsoleMode, 0, sizeof(ConsoleMode));
  memset(mModules, 0, sizeof(mModules)); memset(mArrays, 0, sizeof(mArrays)); mData = NULL;
  memset(RemovalOrder, 0, sizeof(RemovalOrder));
  Installs = FailInstall = Removes = Uninstalls = PackageSize = Blocks = OrderLength = 0;
  RootCloses = FileCloses = Queries = SetModes = Clears = SelectedMode = Waits = Reads = Sends = Locates = 0;
  AllocationStatus = PackageStatus = RemoveStatus = AccessStatus = PathStatus = BlockStatus = EFI_SUCCESS;
  HandleStatus = FsStatus = OpenStatus = ReadStatus = SetModeStatus = ClearStatus = SendStatus = EFI_SUCCESS;
  ExpectedRequest = DirectRequest = NULL; ExpectedModule = NULL;
  Services.InstallProtocolInterface = Install; Services.UninstallProtocolInterface = Uninstall;
  Services.HandleProtocol = Handle; Services.LocateProtocol = Locate; Services.WaitForEvent = Wait;
  Database.NewPackageList = NewPackage; Database.RemovePackageList = RemovePackage; Routing.BlockToConfig = Block; Browser.SendForm = Send;
  Loaded.DeviceHandle = DeviceHandle; FileSystem.OpenVolume = OpenVolume;
  RootFile.Open = FileOpen; RootFile.Close = FileClose; DataFile.Read = FileRead; DataFile.Close = FileClose;
  Console.QueryMode = Query; Console.SetMode = Set; Console.ClearScreen = Clear; Console.Mode = &ConsoleMode; ConsoleMode.MaxMode = 5;
  System.ConOut = &Console; System.ConIn = &Input; Input.ReadKeyStroke = Key;
  for (UINTN i = 0; i < 5; i++) { QueryStatus[i] = EFI_SUCCESS; Dimensions[i][0] = 80; Dimensions[i][1] = 25; }
  gBS = &Services; gST = &System; mDatabase = &Database; mRouting = &Routing;
  FileBytes = 32; for (UINTN i = 0; i < 6; i++) { FileBytes += mSizes[i]; }
  FileData = calloc(1, FileBytes + 1); assert(FileData != NULL);
  memcpy(FileData, "ZEDKOEM1", 8);
  UINTN offset = 32;
  for (UINTN i = 0; i < 6; i++) {
    UINT32 size = mSizes[i]; memcpy(FileData + 8 + i * 4, &size, 4);
    memset(FileData + offset, (UINT8)(0x10 + i), size); offset += size;
  }
}
static void InitModule(OEM_MODULE *module) {
  EFI_GUID store = {0x12345678,0xabcd,0xef01,{2,3,4,5,6,7,8,9}};
  EFI_GUID list = {0x11223344,0x5566,0x7788,{0x99,0xaa,0xbb,0xcc,0xdd,0xee,0xff,0x10}};
  memset(module, 0, sizeof(*module));
  module->VarstoreGuid = store; module->ListGuid = list; module->Name = L"Ab";
  module->Memory = mArrays[2]; module->MemorySize = mSizes[2];
  ExpectedModule = module;
}
static void ReleaseData(void) { if (mData != NULL) { FreePool(mData); mData = NULL; } }

static void TestLoadData(void) {
  Reset(); assert(LoadData(ImageHandle) == EFI_SUCCESS);
  UINTN offset = 32;
  for (UINTN i = 0; i < 6; i++) { assert(mArrays[i] == mData + offset && mArrays[i][0] == 0x10 + i); offset += mSizes[i]; }
  assert(RootCloses == 1 && FileCloses == 1); ReleaseData();
  Reset(); FileData[0] ^= 1; assert(LoadData(ImageHandle) == EFI_COMPROMISED_DATA); ReleaseData();
  Reset(); FileData[8] ^= 1; assert(LoadData(ImageHandle) == EFI_COMPROMISED_DATA); ReleaseData();
  Reset(); FileBytes--; assert(LoadData(ImageHandle) == EFI_COMPROMISED_DATA); ReleaseData();
  Reset(); FileBytes++; assert(LoadData(ImageHandle) == EFI_COMPROMISED_DATA); ReleaseData();
  Reset(); ReadStatus = EFI_DEVICE_ERROR; assert(LoadData(ImageHandle) == EFI_DEVICE_ERROR && RootCloses == 1 && FileCloses == 1); ReleaseData();
  Reset(); AllocationStatus = EFI_OUT_OF_RESOURCES; assert(LoadData(ImageHandle) == EFI_OUT_OF_RESOURCES && RootCloses == 1 && FileCloses == 1 && mData == NULL);
  Reset(); OpenStatus = EFI_NOT_FOUND; assert(LoadData(ImageHandle) == EFI_NOT_FOUND && RootCloses == 1 && FileCloses == 0);
  Reset(); FsStatus = EFI_DEVICE_ERROR; assert(LoadData(ImageHandle) == EFI_DEVICE_ERROR && RootCloses == 0);
  Reset(); HandleStatus = EFI_UNSUPPORTED; assert(LoadData(ImageHandle) == EFI_UNSUPPORTED && RootCloses == 0);
}
static void TestPackages(void) {
  OEM_MODULE module;
  Reset(); assert(LoadData(ImageHandle) == EFI_SUCCESS); InitModule(&module);
  assert(Register(&module, 0) == EFI_SUCCESS && module.Driver == DriverHandle && module.Hii == HiiHandle);
  assert(module.PathInstalled && module.AccessInstalled && Installs == 2);
  assert(sizeof(EFI_HII_PACKAGE_LIST_HEADER) == 20 && sizeof(OEM_PATH) == 24);
  assert(PackageSize == 20 + mSizes[0] + mSizes[1] + 4);
  assert(!memcmp(PackageCopy, &module.ListGuid, 16));
  assert(!memcmp(PackageCopy + 20, mArrays[0], mSizes[0]));
  assert(!memcmp(PackageCopy + 20 + mSizes[0], mArrays[1], mSizes[1]));
  const UINT8 end[] = {4,0,0,0xdf}; assert(!memcmp(PackageCopy + PackageSize - 4, end, 4));
  assert(SameText(module.Header, L"GUID=78563412cdab01ef0203040506070809&NAME=00410062&PATH=01041400443322116655887799aabbccddeeff107fff0400"));
  assert(Unregister(&module) == EFI_SUCCESS && !module.Driver && !module.Hii && !module.PathInstalled && !module.AccessInstalled);
  assert(!strcmp(RemovalOrder, "HAP"));
  assert(Unregister(&module) == EFI_SUCCESS && Removes == 1 && Uninstalls == 2); ReleaseData();
}
static void TestExtractAndReadOnly(void) {
  OEM_MODULE module;
  CHAR16 full[512], *progress, *result;
  Reset(); assert(LoadData(ImageHandle) == EFI_SUCCESS); InitModule(&module); assert(Register(&module, 0) == EFI_SUCCESS);
  CHAR16 *end = Append(full, module.Header); Append(end, L"&OFFSET=0&WIDTH=00000000000006bd"); ExpectedRequest = full;
  assert(Extract(&module.Access, NULL, &progress, &result) == EFI_SUCCESS && progress == NULL && SameText(result, L"VALUE")); FreePool(result);
  assert(Extract(&module.Access, module.Header, &progress, &result) == EFI_SUCCESS && progress == module.Header + StrLen(module.Header)); FreePool(result);
  BlockStatus = EFI_DEVICE_ERROR;
  assert(Extract(&module.Access, module.Header, &progress, &result) == EFI_DEVICE_ERROR && progress == module.Header && result == NULL);
  assert(Extract(&module.Access, NULL, &progress, &result) == EFI_DEVICE_ERROR && progress == NULL && result == NULL);
  BlockStatus = EFI_SUCCESS; end = Append(full, module.Header); Append(end, L"&OFFSET=2&WIDTH=4"); DirectRequest = full;
  assert(Extract(&module.Access, full, &progress, &result) == EFI_SUCCESS && progress == full + 5); FreePool(result);
  BlockStatus = EFI_DEVICE_ERROR;
  assert(Extract(&module.Access, full, &progress, &result) == EFI_DEVICE_ERROR && progress == full + 5 && result == NULL);
  UINTN before = Blocks; CHAR16 wrong[] = L"GUID=wrong";
  assert(Extract(&module.Access, wrong, &progress, &result) == EFI_NOT_FOUND && progress == wrong && result == NULL && Blocks == before);
  end = Append(full, module.Header); *end++ = '&'; while (end < full + 480) { *end++ = 'A'; } *end = 0;
  assert(Extract(&module.Access, full, &progress, &result) == EFI_BAD_BUFFER_SIZE && progress == full && result == NULL && Blocks == before);
  assert(Extract(NULL, NULL, &progress, &result) == EFI_INVALID_PARAMETER);
  assert(Extract(&module.Access, NULL, NULL, &result) == EFI_INVALID_PARAMETER);
  assert(Extract(&module.Access, NULL, &progress, NULL) == EFI_INVALID_PARAMETER);
  UINT8 memory[1725]; memcpy(memory, module.Memory, sizeof(memory));
  EFI_IFR_TYPE_VALUE value; memset(&value, 0xa5, sizeof(value));
  EFI_BROWSER_ACTION_REQUEST request = 99;
  assert(Route(&module.Access, full, &progress) == EFI_ACCESS_DENIED && progress == full && module.RejectedWrites == 1);
  assert(Route(NULL, full, &progress) == EFI_INVALID_PARAMETER);
  assert(Route(&module.Access, NULL, &progress) == EFI_INVALID_PARAMETER);
  assert(Route(&module.Access, full, NULL) == EFI_INVALID_PARAMETER);
  assert(Callback(&module.Access, 3, 0x7000, 0, &value, &request) == EFI_UNSUPPORTED && request == EFI_BROWSER_ACTION_REQUEST_NONE);
  for (UINTN i = 0; i < sizeof(value); i++) { assert(((UINT8 *)&value)[i] == 0xa5); }
  assert(!memcmp(memory, module.Memory, sizeof(memory)));
  assert(Callback(NULL, 0, 0, 0, NULL, NULL) == EFI_UNSUPPORTED);
  assert(Unregister(&module) == EFI_SUCCESS); ReleaseData();
}
static void TestRegistrationAndCleanupFailures(void) {
  OEM_MODULE module;
  for (UINTN failure = 1; failure <= 4; failure++) {
    Reset(); assert(LoadData(ImageHandle) == EFI_SUCCESS); InitModule(&module);
    if (failure <= 2) { FailInstall = failure; }
    if (failure == 3) { AllocationStatus = EFI_OUT_OF_RESOURCES; }
    if (failure == 4) { PackageStatus = EFI_DEVICE_ERROR; }
    assert(EFI_ERROR(Register(&module, 0)) && module.Hii == NULL && Removes == 0);
    assert(module.PathInstalled == (failure > 1) && module.AccessInstalled == (failure > 2));
    assert(Unregister(&module) == EFI_SUCCESS && !module.Driver && !module.PathInstalled && !module.AccessInstalled);
    assert(!strcmp(RemovalOrder, failure == 1 ? "" : failure == 2 ? "P" : "AP")); ReleaseData();
  }
  Reset(); assert(LoadData(ImageHandle) == EFI_SUCCESS); InitModule(&module); assert(Register(&module, 0) == EFI_SUCCESS);
  RemoveStatus = EFI_DEVICE_ERROR; AccessStatus = EFI_ACCESS_DENIED;
  assert(Unregister(&module) == EFI_DEVICE_ERROR && module.Hii && module.Driver && module.AccessInstalled && module.PathInstalled);
  assert(!strcmp(RemovalOrder, "HA"));
  RemoveStatus = AccessStatus = EFI_NOT_FOUND; PathStatus = EFI_ACCESS_DENIED;
  assert(Unregister(&module) == EFI_ACCESS_DENIED && !module.Hii && !module.AccessInstalled && module.PathInstalled && module.Driver);
  PathStatus = EFI_NOT_FOUND; assert(Unregister(&module) == EFI_SUCCESS && !module.Driver && !module.PathInstalled);
  assert(!strcmp(RemovalOrder, "HAHAPP"));
  UINTN oldRemoves = Removes, oldUninstalls = Uninstalls;
  assert(Unregister(&module) == EFI_SUCCESS && Removes == oldRemoves && Uninstalls == oldUninstalls); ReleaseData();
}
static void TestConsole(void) {
  Reset(); System.ConOut = NULL; assert(PrepareConsole() == EFI_UNSUPPORTED);
  System.ConOut = &Console; Console.Mode = NULL; assert(PrepareConsole() == EFI_UNSUPPORTED);
  Console.Mode = &ConsoleMode; ConsoleMode.MaxMode = 0; assert(PrepareConsole() == EFI_UNSUPPORTED && Queries == 0);
  ConsoleMode.MaxMode = 5;
  for (UINTN i = 0; i < 5; i++) { QueryStatus[i] = EFI_DEVICE_ERROR; }
  QueryStatus[0] = EFI_SUCCESS; Dimensions[0][0] = 0;
  assert(PrepareConsole() == EFI_UNSUPPORTED && Queries == 5 && SetModes == 0);
  const UINTN sizes[5][2] = {{80,25},{MAX_UINTN,2},{240,80},{100,40},{125,32}};
  memcpy(Dimensions, sizes, sizeof(Dimensions));
  for (UINTN i = 0; i < 5; i++) { QueryStatus[i] = EFI_SUCCESS; }
  QueryStatus[2] = EFI_DEVICE_ERROR; Queries = 0;
  assert(PrepareConsole() == EFI_SUCCESS && Queries == 5 && SetModes == 1 && SelectedMode == 3 && Clears == 1);
  Queries = SetModes = Clears = 0; SetModeStatus = EFI_DEVICE_ERROR;
  assert(PrepareConsole() == EFI_DEVICE_ERROR && SetModes == 1 && Clears == 0);
  Queries = SetModes = Clears = 0; SetModeStatus = EFI_SUCCESS; ClearStatus = EFI_ACCESS_DENIED;
  assert(PrepareConsole() == EFI_ACCESS_DENIED && SetModes == 1 && Clears == 1);
}
static void TestEntryCleanupAndLifetime(void) {
  Reset(); assert(UefiMain(ImageHandle, &System) == EFI_SUCCESS);
  assert(Sends == 2 && Locates == 3 && Removes == 2 && Uninstalls == 4 && Allocations == Frees);
  Reset(); SendStatus = EFI_ABORTED;
  assert(UefiMain(ImageHandle, &System) == EFI_ABORTED && Sends == 1 && Allocations == Frees);
  Reset(); RemoveStatus = EFI_DEVICE_ERROR; AccessStatus = EFI_ACCESS_DENIED;
  assert(UefiMain(ImageHandle, &System) == EFI_DEVICE_ERROR);
  assert(Waits == 1 && Reads == 1 && Allocations == Frees && !mModules[0].Driver && !mModules[1].Driver);
  Reset(); FailInstall = 4;
  assert(UefiMain(ImageHandle, &System) == EFI_DEVICE_ERROR && Sends == 0 && Allocations == Frees);
}
int main(void) {
  TestLoadData(); TestPackages(); TestExtractAndReadOnly(); TestRegistrationAndCleanupFailures(); TestConsole(); TestEntryCleanupAndLifetime();
  assert(Allocations == Frees); free(FileData);
  puts("OEM preview: new binary loader, original packages, read-only data, cleanup lifetime and console ALL PASS");
  return 0;
}
