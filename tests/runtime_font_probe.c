#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../src/efi/Zedk/Localization/RuntimeFont.c"

typedef struct { UINT8 Data[64]; EFI_HANDLE Driver; BOOLEAN Active; } FAKE_LIST;
static FAKE_LIST lists[12];
static UINTN listCount, allocated, freed, removeCalls, exportCalls;
static UINTN failExport, failRemove;
static BOOLEAN failInstall, failRestore;
static const UINT8 fontPackage[8] = {8, 0, 0, 7, 0, 0, 0, 0};
static UINT8 originalData[2][32];
static EFI_HII_DATABASE_PROTOCOL database;

static EFI_STATUS EFIAPI Allocate(EFI_MEMORY_TYPE type, UINTN size, void **buffer)
{
    (void)type;
    *buffer = malloc(size);
    if (!*buffer) return EFI_OUT_OF_RESOURCES;
    allocated++;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI Free(void *buffer)
{
    assert(buffer);
    free(buffer);
    freed++;
    return EFI_SUCCESS;
}

static void EFIAPI Copy(void *destination, void *source, UINTN length)
{
    memcpy(destination, source, length);
}

static EFI_STATUS EFIAPI Locate(EFI_GUID *guid, void *registration, void **protocol)
{
    (void)guid; (void)registration;
    *protocol = &database;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI List(void *self, UINT8 type, const EFI_GUID *guid, UINTN *size, EFI_HANDLE *handles)
{
    (void)self; (void)guid;
    assert(type == 7);
    UINTN count = 0;
    for (UINTN index = 0; index < listCount; index++) if (lists[index].Active) count++;
    if (!count) return EFI_NOT_FOUND;
    if (!handles || *size < count * sizeof(*handles)) { *size = count * sizeof(*handles); return EFI_BUFFER_TOO_SMALL; }
    *size = count * sizeof(*handles);
    for (UINTN index = 0; index < listCount; index++) if (lists[index].Active) *handles++ = &lists[index];
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI Export(void *self, EFI_HANDLE handle, UINTN *size, EFI_HII_PACKAGE_LIST_HEADER *data)
{
    (void)self;
    FAKE_LIST *list = handle;
    exportCalls++;
    if (failExport && exportCalls == failExport) return EFI_DEVICE_ERROR;
    if (!list->Active) return EFI_NOT_FOUND;
    UINTN length = ((EFI_HII_PACKAGE_LIST_HEADER *)list->Data)->PackageLength;
    if (!data || *size < length) { *size = length; return EFI_BUFFER_TOO_SMALL; }
    *size = length;
    memcpy(data, list->Data, length);
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI Driver(void *self, EFI_HANDLE handle, EFI_HANDLE *driver)
{
    (void)self;
    FAKE_LIST *list = handle;
    if (!list->Active) return EFI_NOT_FOUND;
    *driver = list->Driver;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI Remove(void *self, EFI_HANDLE handle)
{
    (void)self;
    removeCalls++;
    if (failRemove && removeCalls == failRemove) return EFI_DEVICE_ERROR;
    FAKE_LIST *list = handle;
    if (!list->Active) return EFI_NOT_FOUND;
    list->Active = FALSE;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI New(void *self, const EFI_HII_PACKAGE_LIST_HEADER *data, EFI_HANDLE driver, EFI_HANDLE *handle)
{
    (void)self;
    if (failInstall && data->PackageListGuid.Data1 == 0x9c31a7d4) return EFI_OUT_OF_RESOURCES;
    if (failRestore && data->PackageListGuid.Data1 != 0x9c31a7d4) return EFI_DEVICE_ERROR;
    assert(listCount < sizeof(lists) / sizeof(*lists));
    assert(data->PackageLength <= sizeof(lists[0].Data));
    FAKE_LIST *list = &lists[listCount++];
    memcpy(list->Data, data, data->PackageLength);
    list->Driver = driver;
    list->Active = TRUE;
    *handle = list;
    return EFI_SUCCESS;
}

static void Reset(void)
{
    assert(allocated == freed);
    memset(lists, 0, sizeof(lists));
    listCount = 2;
    removeCalls = exportCalls = failExport = failRemove = 0;
    failInstall = FALSE;
    for (UINTN index = 0; index < 2; index++) {
        EFI_HII_PACKAGE_LIST_HEADER *header = (EFI_HII_PACKAGE_LIST_HEADER *)lists[index].Data;
        header->PackageListGuid.Data1 = (UINT32)index + 1;
        header->PackageLength = sizeof(originalData[index]);
        memcpy(lists[index].Data + sizeof(*header), fontPackage, sizeof(fontPackage));
        UINT32 end = 0xDF000004;
        memcpy(lists[index].Data + 28, &end, sizeof(end));
        lists[index].Driver = index ? 0 : (EFI_HANDLE)&lists[11];
        lists[index].Active = TRUE;
        memcpy(originalData[index], lists[index].Data, sizeof(originalData[index]));
    }
}

static void AssertRestored(void)
{
    UINTN matches[2] = {0, 0}, count = 0;
    for (UINTN index = 0; index < listCount; index++) {
        if (!lists[index].Active) continue;
        count++;
        for (UINTN original = 0; original < 2; original++) {
            if (memcmp(lists[index].Data, originalData[original], sizeof(originalData[original]))) continue;
            assert(lists[index].Driver == (original ? 0 : (EFI_HANDLE)&lists[11]));
            matches[original]++;
        }
    }
    assert(count == 2 && matches[0] == 1 && matches[1] == 1);
    assert(allocated == freed);
    assert(!gFontSnapshots && !gFontInstalled && !gFontBs && !gFontDb);
}

int main(void)
{
    EFI_BOOT_SERVICES bs = {0};
    bs.AllocatePool = Allocate; bs.FreePool = Free; bs.CopyMem = Copy; bs.LocateProtocol = Locate;
    database.NewPackageList = New; database.RemovePackageList = Remove;
    database.ListPackageLists = List; database.ExportPackageLists = Export; database.GetPackageListHandle = Driver;
    assert(RuntimeFontStop() == EFI_SUCCESS);
    assert(RuntimeFontStart(0, fontPackage, sizeof(fontPackage)) == EFI_INVALID_PARAMETER);
    assert(RuntimeFontStart(&bs, fontPackage, 7) == EFI_INVALID_PARAMETER);
    Reset();
    assert(RuntimeFontStart(&bs, fontPackage, sizeof(fontPackage)) == EFI_SUCCESS);
    assert(!lists[0].Active && !lists[1].Active && lists[2].Active);
    assert(RuntimeFontStart(&bs, fontPackage, sizeof(fontPackage)) == EFI_ALREADY_STARTED);
    assert(RuntimeFontStop() == EFI_SUCCESS);
    AssertRestored();
    Reset();
    assert(RuntimeFontStart(&bs, fontPackage, sizeof(fontPackage)) == EFI_SUCCESS);
    failRestore = TRUE;
    assert(RuntimeFontStop() == EFI_DEVICE_ERROR && gFontSnapshots && gFontBs && allocated > freed);
    failRestore = FALSE;
    assert(RuntimeFontStop() == EFI_SUCCESS);
    AssertRestored();
    assert(RuntimeFontStop() == EFI_SUCCESS);
    Reset();
    failExport = 4;
    assert(RuntimeFontStart(&bs, fontPackage, sizeof(fontPackage)) == EFI_DEVICE_ERROR);
    assert(removeCalls == 0 && listCount == 2);
    AssertRestored();
    Reset();
    failInstall = TRUE;
    assert(RuntimeFontStart(&bs, fontPackage, sizeof(fontPackage)) == EFI_OUT_OF_RESOURCES);
    AssertRestored();
    Reset();
    failRemove = 2;
    assert(RuntimeFontStart(&bs, fontPackage, sizeof(fontPackage)) == EFI_DEVICE_ERROR);
    AssertRestored();
    Reset();
    ((EFI_HII_PACKAGE_LIST_HEADER *)lists[0].Data)->PackageLength = 52;
    UINT32 other = 0x01000014, end = 0xDF000004;
    memcpy(lists[0].Data + 28, &other, sizeof(other));
    memcpy(lists[0].Data + 48, &end, sizeof(end));
    UINT8 mixed[52];
    memcpy(mixed, lists[0].Data, sizeof(mixed));
    assert(RuntimeFontStart(&bs, fontPackage, sizeof(fontPackage)) == EFI_UNSUPPORTED);
    assert(removeCalls == 0 && listCount == 2 && lists[0].Active && lists[1].Active);
    assert(memcmp(mixed, lists[0].Data, sizeof(mixed)) == 0 && allocated == freed);
    puts("RUNTIME FONT ALL PASS");
    return 0;
}
