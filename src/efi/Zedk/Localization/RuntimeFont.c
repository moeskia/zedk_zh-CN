#include <Uefi.h>
#include <Protocol/HiiDatabase.h>
#include <Library/ZedkLocalizationLib.h>

typedef struct RF_SNAPSHOT {
    struct RF_SNAPSHOT *Next;
    EFI_HANDLE Handle;
    BOOLEAN Removed;
    EFI_HANDLE Driver;
    UINT8 Data[];
} RF_SNAPSHOT;

static EFI_BOOT_SERVICES *gFontBs;
static EFI_HII_DATABASE_PROTOCOL *gFontDb;
static RF_SNAPSHOT *gFontSnapshots;
static EFI_HANDLE gFontInstalled;

EFI_STATUS RuntimeFontStop(VOID)
{
    if (!gFontBs) return EFI_SUCCESS;
    EFI_STATUS result = EFI_SUCCESS;
    RF_SNAPSHOT **next = &gFontSnapshots;
    while (*next) {
        RF_SNAPSHOT *snapshot = *next;
        if (snapshot->Removed) {
            EFI_HANDLE restored = 0;
            EFI_STATUS status = gFontDb->NewPackageList(
                gFontDb, (const EFI_HII_PACKAGE_LIST_HEADER *)snapshot->Data, snapshot->Driver, &restored);
            if (EFI_ERROR(status)) {
                if (!EFI_ERROR(result)) result = status;
                next = &snapshot->Next;
                continue;
            }
        }
        *next = snapshot->Next;
        gFontBs->FreePool(snapshot);
    }
    if (!gFontSnapshots && gFontInstalled) {
        EFI_STATUS status = gFontDb->RemovePackageList(gFontDb, gFontInstalled);
        if (EFI_ERROR(status) && status != EFI_NOT_FOUND) result = status;
        else gFontInstalled = 0;
    }
    if (!gFontSnapshots && !gFontInstalled) { gFontDb = 0; gFontBs = 0; }
    return result;
}

EFI_STATUS RuntimeFontStart(EFI_BOOT_SERVICES *bs, const UINT8 *package, UINTN length)
{
    EFI_GUID databaseGuid = {0xef9fc172,0xa1b2,0x4693,{0xb3,0x27,0x6d,0x32,0xfc,0x41,0x60,0x42}};
    EFI_GUID fontGuid = {0x9c31a7d4,0x5e82,0x4b06,{0x87,0x1d,0x63,0x2f,0x94,0x0a,0xc8,0x51}};
    if (gFontBs) return EFI_ALREADY_STARTED;
    if (!bs || !package || length < 8 || length > 0xFFFFFF || package[3] != 0x07 ||
        ((UINTN)package[0] | ((UINTN)package[1] << 8) | ((UINTN)package[2] << 16)) != length)
        return EFI_INVALID_PARAMETER;
    EFI_HANDLE *handles = 0;
    EFI_HII_PACKAGE_LIST_HEADER *list = 0;
    gFontBs = bs;
    EFI_STATUS status = bs->LocateProtocol(&databaseGuid, 0, (void **)&gFontDb);
    if (EFI_ERROR(status)) goto fail;
    UINTN handleSize = 0;
    status = gFontDb->ListPackageLists(gFontDb, 0x07, 0, &handleSize, 0);
    if (status == EFI_BUFFER_TOO_SMALL) {
        if (!handleSize || handleSize % sizeof(*handles)) { status = EFI_DEVICE_ERROR; goto fail; }
        UINTN capacity = handleSize;
        status = bs->AllocatePool(EfiBootServicesData, capacity, (void **)&handles);
        if (EFI_ERROR(status)) goto fail;
        status = gFontDb->ListPackageLists(gFontDb, 0x07, 0, &handleSize, handles);
        if (status == EFI_NOT_FOUND) handleSize = 0;
        else if (EFI_ERROR(status)) goto fail;
        if (handleSize > capacity || handleSize % sizeof(*handles)) { status = EFI_DEVICE_ERROR; goto fail; }
        for (UINTN index = 0; index < handleSize / sizeof(*handles); index++) {
            UINTN size = 0;
            status = gFontDb->ExportPackageLists(gFontDb, handles[index], &size, 0);
            if (status != EFI_BUFFER_TOO_SMALL || size < sizeof(EFI_HII_PACKAGE_LIST_HEADER) + 4) {
                if (!EFI_ERROR(status)) status = EFI_DEVICE_ERROR;
                goto fail;
            }
            if (size > (UINTN)~0 - sizeof(RF_SNAPSHOT)) { status = EFI_OUT_OF_RESOURCES; goto fail; }
            RF_SNAPSHOT *snapshot = 0;
            status = bs->AllocatePool(EfiBootServicesData, sizeof(*snapshot) + size, (void **)&snapshot);
            if (EFI_ERROR(status)) goto fail;
            snapshot->Handle = handles[index];
            snapshot->Driver = 0;
            snapshot->Removed = FALSE;
            snapshot->Next = gFontSnapshots;
            gFontSnapshots = snapshot;
            UINTN exportSize = size;
            status = gFontDb->ExportPackageLists(gFontDb, handles[index], &size, (EFI_HII_PACKAGE_LIST_HEADER *)snapshot->Data);
            if (EFI_ERROR(status)) goto fail;
            if (size < sizeof(EFI_HII_PACKAGE_LIST_HEADER) + 4 || size > exportSize ||
                size != ((EFI_HII_PACKAGE_LIST_HEADER *)snapshot->Data)->PackageLength) {
                status = EFI_DEVICE_ERROR; goto fail;
            }
            UINTN offset = sizeof(EFI_HII_PACKAGE_LIST_HEADER);
            BOOLEAN hasFont = FALSE, hasEnd = FALSE;
            while (size - offset >= 4) {
                UINT32 header;
                bs->CopyMem(&header, snapshot->Data + offset, sizeof(header));
                UINTN packageSize = header & 0xFFFFFF;
                UINT8 type = (UINT8)(header >> 24);
                if (packageSize < 4 || packageSize > size - offset) break;
                if (type == 0xDF) {
                    hasEnd = packageSize == 4 && offset + 4 == size;
                    break;
                }
                // Re-registering a mixed list would invalidate non-font clients' HII handles.
                if (type != 0x07) { status = EFI_UNSUPPORTED; goto fail; }
                if (packageSize < 8) break;
                hasFont = TRUE;
                offset += packageSize;
            }
            if (!hasFont || !hasEnd) { status = EFI_DEVICE_ERROR; goto fail; }
            status = gFontDb->GetPackageListHandle(gFontDb, handles[index], &snapshot->Driver);
            if (EFI_ERROR(status)) goto fail;
        }
        bs->FreePool(handles);
        handles = 0;
    } else if (status != EFI_NOT_FOUND) {
        if (!EFI_ERROR(status)) status = EFI_DEVICE_ERROR;
        goto fail;
    }
    UINTN listSize = sizeof(*list) + length + 4;
    status = bs->AllocatePool(EfiBootServicesData, listSize, (void **)&list);
    if (EFI_ERROR(status)) goto fail;
    bs->CopyMem(&list->PackageListGuid, &fontGuid, sizeof(fontGuid));
    list->PackageLength = (UINT32)listSize;
    bs->CopyMem((UINT8 *)list + sizeof(*list), (void *)package, length);
    UINT32 end = 0xDF000004;
    bs->CopyMem((UINT8 *)list + sizeof(*list) + length, &end, sizeof(end));
    // All snapshots and the new list exist before the first destructive operation.
    for (RF_SNAPSHOT *snapshot = gFontSnapshots; snapshot; snapshot = snapshot->Next) {
        status = gFontDb->RemovePackageList(gFontDb, snapshot->Handle);
        if (status == EFI_NOT_FOUND) continue;
        if (EFI_ERROR(status)) goto fail;
        snapshot->Removed = TRUE;
    }
    status = gFontDb->NewPackageList(gFontDb, list, 0, &gFontInstalled);
    bs->FreePool(list);
    list = 0;
    if (!EFI_ERROR(status)) return status;
fail:
    if (list) bs->FreePool(list);
    if (handles) bs->FreePool(handles);
    {
        EFI_STATUS restored = RuntimeFontStop();
        return EFI_ERROR(restored) ? restored : status;
    }
}
