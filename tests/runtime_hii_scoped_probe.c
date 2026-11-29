#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "RuntimeHii.c"

static CONST EFI_GUID secure = {0x5daf50a5,0xea81,0x4de2,{0x8f,0x9b,0xca,0xbd,0xa9,0xcf,0x5c,0x14}};
static BOOLEAN failExport, failAllocation, malformed, securePackage = TRUE;
static UINTN exportCalls, allocations;
static CONST CHAR16 *current = L"Disabled";

static UINTN TextBytes(CONST CHAR16 *text)
{
    UINTN length = 0;
    while (text[length]) length++;
    return (length + 1) * sizeof(CHAR16);
}

static EFI_STATUS EFIAPI Allocate(EFI_MEMORY_TYPE type, UINTN size, VOID **value)
{
    (VOID)type;
    if (failAllocation) return EFI_OUT_OF_RESOURCES;
    UINTN *block = malloc(sizeof(*block) + size + 8);
    if (!block) return EFI_OUT_OF_RESOURCES;
    *block = size;
    *value = block + 1;
    memset((UINT8 *)*value + size, 0xA5, 8);
    allocations++;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI Free(VOID *value)
{
    UINTN *block = (UINTN *)value - 1;
    for (UINTN index = 0; index < 8; index++) assert(((UINT8 *)value)[*block + index] == 0xA5);
    free(block); allocations--; return EFI_SUCCESS;
}
static VOID EFIAPI Copy(VOID *to, VOID *from, UINTN size) { memcpy(to, from, size); }
static EFI_STATUS EFIAPI Signal(EFI_EVENT event) { (VOID)event; return EFI_SUCCESS; }

static EFI_STATUS EFIAPI Export(CONST EFI_HII_DATABASE_PROTOCOL *self, EFI_HII_HANDLE handle,
                                UINTN *size, EFI_HII_PACKAGE_LIST_HEADER *list)
{
    (VOID)self;
    exportCalls++;
    if (failExport) return EFI_DEVICE_ERROR;
    if (*size < sizeof(*list)) { *size = sizeof(*list); return EFI_BUFFER_TOO_SMALL; }
    memset(list, 0, sizeof(*list));
    if (handle == (EFI_HII_HANDLE)2 && securePackage) list->PackageListGuid = secure;
    list->PackageLength = malformed ? 1 : sizeof(*list);
    *size = sizeof(*list);
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI Read(CONST EFI_HII_STRING_PROTOCOL *self, CONST CHAR8 *language,
                              EFI_HII_HANDLE handle, EFI_STRING_ID id, EFI_STRING text,
                              UINTN *size, EFI_FONT_INFO **font)
{
    (VOID)self; (VOID)language; (VOID)handle; (VOID)id;
    UINTN required = TextBytes(current);
    if (*size < required) { *size = required; return EFI_BUFFER_TOO_SMALL; }
    if (font) {
        EFI_STATUS status = Allocate(EfiBootServicesData, 8, (VOID **)font);
        if (EFI_ERROR(status)) return status;
    }
    memcpy(text, current, required);
    *size = required;
    return EFI_SUCCESS;
}

static VOID Check(EFI_HII_HANDLE handle, CONST CHAR16 *expected)
{
    CHAR16 output[64];
    UINTN size = sizeof(output);
    assert(gRuntimeString->GetString(gRuntimeString, "en-US", handle, 50000, output, &size, NULL) == EFI_SUCCESS);
    assert(RuntimeTextEqual(output, expected));
}

int main(VOID)
{
    EFI_BOOT_SERVICES bs = {0};
    EFI_HII_STRING_PROTOCOL strings = {0};
    EFI_HII_DATABASE_PROTOCOL database = {0};
    bs.AllocatePool = Allocate; bs.FreePool = Free; bs.CopyMem = Copy; bs.SignalEvent = Signal;
    database.ExportPackageLists = Export;
    strings.GetString = RuntimeReadGetString;
    gRuntimeBs = &bs; gRuntimeDb = &database; gRuntimeString = &strings;
    gRuntimeOriginalGetString = Read;
    assert(Allocate(EfiBootServicesData, RUNTIME_SOURCE_BYTES, (VOID **)&gRuntimeReadText) == EFI_SUCCESS);
    CONST RT_TRANSLATION *translated = NULL;
    for (UINTN index = 0; index < RUNTIME_SCOPED_COUNT; index++)
        if (CompareGuid(&secure, &gRuntimeScopedTranslations[index].PackageGuid) &&
            RuntimeTextEqual(L"Disabled", gRuntimeScopedTranslations[index].Entry.Source))
            translated = &gRuntimeScopedTranslations[index].Entry;
    assert(translated && !RuntimeLookupText(50000, L"Disabled"));
    Check((EFI_HII_HANDLE)1, L"Disabled");
    Check((EFI_HII_HANDLE)2, translated->Translation);
    UINTN size = 0;
    EFI_FONT_INFO *font = (EFI_FONT_INFO *)0xAABB;
    assert(strings.GetString(&strings, "en-US", (EFI_HII_HANDLE)2, 50000, NULL, &size, &font) == EFI_BUFFER_TOO_SMALL);
    assert(size == TextBytes(translated->Translation) && font == (EFI_FONT_INFO *)0xAABB);
    CHAR16 shortBuffer[64]; memset(shortBuffer, 0x44, sizeof(shortBuffer));
    size--;
    assert(strings.GetString(&strings, "en-US", (EFI_HII_HANDLE)2, 50000, shortBuffer, &size, &font) == EFI_BUFFER_TOO_SMALL);
    assert(size == TextBytes(translated->Translation) && shortBuffer[0] == 0x4444 && font == (EFI_FONT_INFO *)0xAABB);
    CHAR16 *exact;
    assert(Allocate(EfiBootServicesData, size, (VOID **)&exact) == EFI_SUCCESS);
    assert(strings.GetString(&strings, "en-US", (EFI_HII_HANDLE)2, 50000, exact, &size, &font) == EFI_SUCCESS);
    assert(size == TextBytes(translated->Translation) && RuntimeTextEqual(exact, translated->Translation));
    assert(font && font != (EFI_FONT_INFO *)0xAABB);
    Free(font); Free(exact);
    UINTN before = exportCalls;
    Check((EFI_HII_HANDLE)2, translated->Translation);
    assert(exportCalls == before);
    RuntimeInvalidateOwned((EFI_HII_HANDLE)2);
    failExport = TRUE;
    Check((EFI_HII_HANDLE)2, L"Disabled");
    failExport = FALSE;
    Check((EFI_HII_HANDLE)2, translated->Translation);
    RuntimeInvalidateOwned((EFI_HII_HANDLE)2);
    failAllocation = TRUE;
    Check((EFI_HII_HANDLE)2, L"Disabled");
    failAllocation = FALSE;
    Check((EFI_HII_HANDLE)2, translated->Translation);
    RuntimeInvalidateOwned((EFI_HII_HANDLE)2);
    malformed = TRUE;
    Check((EFI_HII_HANDLE)2, L"Disabled");
    malformed = FALSE;
    Check((EFI_HII_HANDLE)2, translated->Translation);
    securePackage = FALSE;
    assert(RuntimePackageAdded(EFI_HII_PACKAGE_STRINGS, NULL, NULL, (EFI_HII_HANDLE)2, EFI_HII_DATABASE_NOTIFY_ADD_PACK) == EFI_SUCCESS);
    Check((EFI_HII_HANDLE)2, L"Disabled");
    securePackage = TRUE;
    assert(RuntimePackageAdded(EFI_HII_PACKAGE_STRINGS, NULL, NULL, (EFI_HII_HANDLE)2, EFI_HII_DATABASE_NOTIFY_NEW_PACK) == EFI_SUCCESS);
    Check((EFI_HII_HANDLE)2, translated->Translation);
    current = L"English"; Check((EFI_HII_HANDLE)2, current);
    current = L"Standard English"; Check((EFI_HII_HANDLE)2, current);
    current = L"UNMATCHED OEM VALUE"; Check((EFI_HII_HANDLE)1, current);
    current = L"Disabled";
    assert(!gRuntimeChanges);
    assert(RuntimeHiiStop() == EFI_SUCCESS && allocations == 0 && strings.GetString == Read);
    assert(!gRuntimeOwned && !gRuntimePending && !gRuntimeReadText && !gRuntimeOriginalGetString);
    puts("RUNTIME HII SCOPED ALL PASS");
    return 0;
}
