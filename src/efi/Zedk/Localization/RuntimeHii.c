#include <Uefi.h>
#include <Protocol/HiiDatabase.h>
#include <Protocol/HiiString.h>
#include <Library/BaseMemoryLib.h>
#include <Library/ZedkLocalizationLib.h>

typedef struct {
    UINT16 Id;
    const CHAR16 *Source;
    const CHAR16 *Translation;
} RT_TRANSLATION;

typedef struct {
    EFI_GUID PackageGuid;
    RT_TRANSLATION Entry;
} RT_SCOPED_TRANSLATION;

#include "Generated/RuntimeStrings.h"
#include "Generated/OwnedGuids.h"
#ifndef RUNTIME_SCOPED_COUNT
#define RUNTIME_SCOPED_COUNT 0
static const RT_SCOPED_TRANSLATION gRuntimeScopedTranslations[] = {{{0}, {0, 0, 0}}};
#endif

typedef struct RT_PENDING {
    EFI_HANDLE Handle;
    struct RT_PENDING *Next;
} RT_PENDING;

typedef struct RT_CHANGE {
    EFI_HANDLE Handle;
    const RT_TRANSLATION *Entry;
    struct RT_CHANGE *Next;
    CHAR8 Language[1];
} RT_CHANGE;

static EFI_BOOT_SERVICES *gRuntimeBs;
static EFI_HII_DATABASE_PROTOCOL *gRuntimeDb;
static EFI_HII_STRING_PROTOCOL *gRuntimeString;
static EFI_EVENT gRuntimeEvent;
static EFI_HANDLE gRuntimeNotify[2];
static RT_PENDING *gRuntimePending;
static RT_CHANGE *gRuntimeChanges;
static CHAR16 *gRuntimeRestoreText;
static UINTN gRuntimeRestoreBytes;
static BOOLEAN gRuntimeBusy;
static UINTN gRuntimeChanged;
static UINTN gRuntimeFailures;
static EFI_HII_GET_STRING gRuntimeOriginalGetString;
static CHAR16 *gRuntimeReadText;
static BOOLEAN gRuntimeReadBusy;

typedef struct RT_OWNED {
    EFI_HII_HANDLE Handle;
    BOOLEAN Owned;
    BOOLEAN PackageGuidValid;
    EFI_GUID PackageGuid;
    struct RT_OWNED *Next;
} RT_OWNED;

static RT_OWNED *gRuntimeOwned;

static void RuntimeInvalidateOwned(EFI_HII_HANDLE handle)
{
    RT_OWNED **next = &gRuntimeOwned;
    while (*next) {
        RT_OWNED *item = *next;
        if (item->Handle == handle) {
            *next = item->Next;
            gRuntimeBs->FreePool(item);
            return;
        }
        next = &item->Next;
    }
}

static RT_OWNED *RuntimePackageInfo(EFI_HII_HANDLE handle)
{
    UINTN size = 0;
    EFI_STATUS status;
    EFI_HII_PACKAGE_LIST_HEADER *list = NULL;
    CHAR8 *languages = NULL;
    BOOLEAN owned = FALSE;
    EFI_GUID packageGuid;
    for (RT_OWNED *item = gRuntimeOwned; item; item = item->Next)
        if (item->Handle == handle) return item;
    if (!gRuntimeDb || !gRuntimeDb->ExportPackageLists) return NULL;
    status = gRuntimeDb->ExportPackageLists(gRuntimeDb, handle, &size, NULL);
    if (status != EFI_BUFFER_TOO_SMALL || size < sizeof(*list)) return NULL;
    status = gRuntimeBs->AllocatePool(EfiBootServicesData, size, (void **)&list);
    if (EFI_ERROR(status)) return NULL;
    status = gRuntimeDb->ExportPackageLists(gRuntimeDb, handle, &size, list);
    if (!EFI_ERROR(status) && size >= sizeof(*list) && list->PackageLength >= sizeof(*list) && list->PackageLength <= size) {
        packageGuid = list->PackageListGuid;
        UINTN count = RUNTIME_OWNED_GUID_COUNT;
        for (UINTN index = 0; index < count; index++)
            if (CompareGuid(&list->PackageListGuid, &gRuntimeOwnedGuids[index])) { owned = TRUE; break; }
    } else { gRuntimeBs->FreePool(list); return NULL; }
    gRuntimeBs->FreePool(list);
    size = 0;
    if (owned && gRuntimeString->GetLanguages(gRuntimeString, handle, NULL, &size) == EFI_BUFFER_TOO_SMALL) {
        status = gRuntimeBs->AllocatePool(EfiBootServicesData, size + 1, (void **)&languages);
        owned = FALSE;
        if (!EFI_ERROR(status)) {
            languages[size] = 0;
            status = gRuntimeString->GetLanguages(gRuntimeString, handle, languages, &size);
            if (!EFI_ERROR(status)) for (CHAR8 *language = languages; *language;) {
                CHAR8 *end = language;
                while (*end && *end != ';') end++;
                if (end - language == 5 && language[0] == 'z' && language[1] == 'h' &&
                    language[2] == '-' && language[3] == 'C' && language[4] == 'N') { owned = TRUE; break; }
                language = *end ? end + 1 : end;
            }
            gRuntimeBs->FreePool(languages);
        }
    } else owned = FALSE;
    RT_OWNED *item;
    status = gRuntimeBs->AllocatePool(EfiBootServicesData, sizeof(*item), (void **)&item);
    if (!EFI_ERROR(status)) {
        item->Handle = handle; item->Owned = owned; item->PackageGuid = packageGuid; item->PackageGuidValid = TRUE;
        item->Next = gRuntimeOwned; gRuntimeOwned = item;
        return item;
    }
    return NULL;
}

static BOOLEAN RuntimeOwnedHandle(EFI_HII_HANDLE handle)
{
    RT_OWNED *item = RuntimePackageInfo(handle);
    return item && item->Owned;
}

static BOOLEAN RuntimeTextEqual(const CHAR16 *a, const CHAR16 *b)
{
    while (*a && *a == *b) { a++; b++; }
    return *a == *b;
}

static EFI_STATUS RuntimeRawGetString(CONST EFI_HII_STRING_PROTOCOL *self, const CHAR8 *language, EFI_HANDLE handle,
                                      UINT16 id, CHAR16 *text, UINTN *size, EFI_FONT_INFO **font)
{
    EFI_HII_GET_STRING read = gRuntimeOriginalGetString ? gRuntimeOriginalGetString : gRuntimeString->GetString;
    return read(self, language, handle, id, text, size, font);
}

static EFI_STATUS RuntimeReadNativeChinese(CONST EFI_HII_STRING_PROTOCOL *self, EFI_HII_GET_STRING read,
                                           EFI_HII_HANDLE handle, UINT16 id,
                                           CHAR16 *text, UINTN *size, EFI_FONT_INFO **font)
{
    UINTN nativeSize = 0;
    EFI_FONT_INFO *nativeFont = 0;
    CHAR16 *nativeText = 0;
    EFI_STATUS status = read(self, "zh-CN", handle, id, 0, &nativeSize, 0);
    if (status != EFI_BUFFER_TOO_SMALL) return status;
    if (nativeSize < sizeof(CHAR16) || nativeSize % sizeof(CHAR16)) return EFI_COMPROMISED_DATA;
    status = gRuntimeBs->AllocatePool(EfiBootServicesData, nativeSize, (void **)&nativeText);
    if (EFI_ERROR(status)) return status;
    UINTN units = 0, required = 0;
    for (UINTN pass = 0; pass < (font ? 2 : 1); pass++) {
        UINTN readSize = nativeSize;
        status = read(self, "zh-CN", handle, id, nativeText, &readSize, pass ? &nativeFont : 0);
        if (EFI_ERROR(status)) goto done;
        if (readSize < sizeof(CHAR16) || readSize > nativeSize || readSize % sizeof(CHAR16) ||
            nativeText[readSize / sizeof(CHAR16) - 1]) {
            status = EFI_COMPROMISED_DATA;
            goto done;
        }
        units = readSize / sizeof(CHAR16) - 1;
        UINTN cleanUnits = 0;
        for (UINTN index = 0; index < units; index++)
            if (nativeText[index] != 0xFFF0 && nativeText[index] != 0xFFF1) cleanUnits++;
        required = (cleanUnits + 1) * sizeof(CHAR16);
        if (*size < required) {
            *size = required;
            status = EFI_BUFFER_TOO_SMALL;
            goto done;
        }
    }
    UINTN output = 0;
    for (UINTN index = 0; index < units; index++) {
        if (nativeText[index] == 0xFFF0 || nativeText[index] == 0xFFF1) continue;
        text[output++] = nativeText[index];
    }
    text[output] = CHAR_NULL;
    *size = required;
    if (font) { *font = nativeFont; nativeFont = 0; }
    status = EFI_SUCCESS;
done:
    if (nativeFont) gRuntimeBs->FreePool(nativeFont);
    gRuntimeBs->FreePool(nativeText);
    return status;
}

static CHAR16 RuntimeSourceUnit(const CHAR16 **source)
{
    CHAR16 unit = *(*source)++;
    if (unit == '\r') {
        if (**source == '\n') (*source)++;
        return '\n';
    }
    return unit;
}

static INTN RuntimeCompareSource(const CHAR16 *a, const CHAR16 *b)
{
    for (;;) {
        CHAR16 first = RuntimeSourceUnit(&a), second = RuntimeSourceUnit(&b);
        if (first != second) return first < second ? -1 : 1;
        if (!first) return 0;
    }
}

static const RT_TRANSLATION *RuntimeLookupText(UINT16 id, const CHAR16 *source)
{
    if (id > 0 && id <= RUNTIME_MAX_STRING_ID) {
        for (UINTN index = gRuntimeOffsets[id]; index < gRuntimeOffsets[id + 1]; index++) {
            if (RuntimeTextEqual(source, gRuntimeTranslations[index].Source))
                return &gRuntimeTranslations[index];
        }
    }
    UINTN first = 0, last = RUNTIME_SOURCE_COUNT;
    while (first < last) {
        UINTN middle = first + (last - first) / 2;
        const RT_TRANSLATION *entry = &gRuntimeTranslations[gRuntimeSourceIndex[middle]];
        INTN compared = RuntimeCompareSource(source, entry->Source);
        if (!compared) return entry;
        if (compared < 0) last = middle;
        else first = middle + 1;
    }
    return 0;
}

static const RT_TRANSLATION *RuntimeLookupHandleText(EFI_HII_HANDLE handle, UINT16 id, const CHAR16 *source)
{
    RT_OWNED *item = RuntimePackageInfo(handle);
    if (item && item->PackageGuidValid) {
        UINTN count = RUNTIME_SCOPED_COUNT;
        for (UINTN index = 0; index < count; index++) {
            const RT_SCOPED_TRANSLATION *scoped = &gRuntimeScopedTranslations[index];
            if (CompareGuid(&item->PackageGuid, &scoped->PackageGuid) && !RuntimeCompareSource(source, scoped->Entry.Source))
                return &scoped->Entry;
        }
    }
    return RuntimeLookupText(id, source);
}

static BOOLEAN RuntimeFormatPbsFirmwareBytes(EFI_HII_HANDLE handle, UINT16 id, const CHAR16 *source, CHAR16 *output)
{
    static CONST EFI_GUID pbs = {0xb863b959,0x0ec6,0x4033,{0x99,0xc1,0x8f,0xd8,0x9f,0x04,0x02,0x22}};
    static CONST CHAR16 hex[] = L"0123456789ABCDEF";
    UINTN count;
    BOOLEAN binary = FALSE;
    if (id == 384 || id == 394) count = 4;
    else if (id == 386 || id == 396) count = 8;
    else return FALSE;
    for (UINTN index = 0; index < count; index++) {
        if (!source[index] || source[index] > 0xFF) return FALSE;
        if (source[index] < 0x20 || source[index] > 0x7E) binary = TRUE;
    }
    if (source[count] || !binary) return FALSE;
    RT_OWNED *item = RuntimePackageInfo(handle);
    if (!item || !item->PackageGuidValid || !CompareGuid(&item->PackageGuid, &pbs)) return FALSE;
    // PBS uses %c for these EC bytes, including unavailable values such as 0xFF.
    for (UINTN index = 0; index < count; index++) {
        output[index * 3] = hex[source[index] >> 4];
        output[index * 3 + 1] = hex[source[index] & 0xF];
        output[index * 3 + 2] = index + 1 == count ? CHAR_NULL : '.';
    }
    return TRUE;
}

static EFI_STATUS EFIAPI RuntimeReadGetString(CONST EFI_HII_STRING_PROTOCOL *self, const CHAR8 *language, EFI_HANDLE handle,
                                              UINT16 id, CHAR16 *text, UINTN *size, EFI_FONT_INFO **font)
{
    EFI_HII_GET_STRING read = gRuntimeOriginalGetString;
    if (!read) return EFI_NOT_STARTED;
    if (gRuntimeReadBusy || !gRuntimeReadText || !self || !language || !handle || !id || !size || (!text && *size))
        return read(self, language, handle, id, text, size, font);
    gRuntimeReadBusy = TRUE;
    if (id > 1 && RuntimeOwnedHandle(handle)) {
        EFI_STATUS native = RuntimeReadNativeChinese(self, read, handle, id, text, size, font);
        if (native != EFI_NOT_FOUND && native != EFI_INVALID_LANGUAGE) {
            gRuntimeReadBusy = FALSE;
            return native;
        }
    }
    UINTN sourceSize = RUNTIME_SOURCE_BYTES;
    EFI_FONT_INFO *sourceFont = 0;
    EFI_STATUS status = read(self, language, handle, id, gRuntimeReadText, &sourceSize, 0);
    if (EFI_ERROR(status) && status != EFI_BUFFER_TOO_SMALL) {
        if (sourceFont) gRuntimeBs->FreePool(sourceFont);
        gRuntimeReadBusy = FALSE;
        return status;
    }
    if (status != EFI_SUCCESS || sourceSize < sizeof(CHAR16) || sourceSize > RUNTIME_SOURCE_BYTES ||
        sourceSize % sizeof(CHAR16) || gRuntimeReadText[sourceSize / sizeof(CHAR16) - 1]) goto original;
    CHAR16 firmwareText[24];
    RT_TRANSLATION firmwareEntry = {id, 0, firmwareText};
    BOOLEAN firmwareBytes = RuntimeFormatPbsFirmwareBytes(handle, id, gRuntimeReadText, firmwareText);
    const RT_TRANSLATION *entry = firmwareBytes ? &firmwareEntry : RuntimeLookupHandleText(handle, id, gRuntimeReadText);
    if (!entry) goto original;
    UINTN length = 0;
    while (entry->Translation[length]) length++;
    UINTN required = (length + 1) * sizeof(CHAR16);
    if (*size < required) {
        *size = required;
        if (sourceFont) gRuntimeBs->FreePool(sourceFont);
        gRuntimeReadBusy = FALSE;
        return EFI_BUFFER_TOO_SMALL;
    }
    if (font) {
        sourceSize = RUNTIME_SOURCE_BYTES;
        status = read(self, language, handle, id, gRuntimeReadText, &sourceSize, &sourceFont);
        if (EFI_ERROR(status) && status != EFI_BUFFER_TOO_SMALL) {
            if (sourceFont) gRuntimeBs->FreePool(sourceFont);
            gRuntimeReadBusy = FALSE;
            return status;
        }
        if (status != EFI_SUCCESS || sourceSize < sizeof(CHAR16) || sourceSize > RUNTIME_SOURCE_BYTES ||
            sourceSize % sizeof(CHAR16) || gRuntimeReadText[sourceSize / sizeof(CHAR16) - 1]) goto original;
        if (firmwareBytes) {
            CHAR16 latest[24];
            if (!RuntimeFormatPbsFirmwareBytes(handle, id, gRuntimeReadText, latest) ||
                !RuntimeTextEqual(latest, firmwareText)) goto original;
        } else if (RuntimeLookupHandleText(handle, id, gRuntimeReadText) != entry) goto original;
    }
    gRuntimeBs->CopyMem(text, (void *)entry->Translation, required);
    *size = required;
    if (font) *font = sourceFont;
    gRuntimeReadBusy = FALSE;
    return EFI_SUCCESS;
original:
    if (sourceFont) gRuntimeBs->FreePool(sourceFont);
    status = read(self, language, handle, id, text, size, font);
    gRuntimeReadBusy = FALSE;
    return status;
}

static RT_CHANGE *RuntimeFindChange(EFI_HANDLE handle, UINT16 id, const CHAR8 *language)
{
    for (RT_CHANGE *change = gRuntimeChanges; change; change = change->Next) {
        if (change->Handle != handle || change->Entry->Id != id) continue;
        UINTN index = 0;
        while (language[index] && language[index] == change->Language[index]) index++;
        if (language[index] == change->Language[index]) return change;
    }
    return 0;
}

static void RuntimeTranslateHandle(EFI_HANDLE handle)
{
    if (RuntimeOwnedHandle(handle)) return;
    UINTN languageSize = 0;
    EFI_STATUS status = gRuntimeString->GetLanguages(gRuntimeString, handle, 0, &languageSize);
    if (status != EFI_BUFFER_TOO_SMALL || languageSize == 0) return;
    CHAR8 *languages = 0;
    CHAR16 *source = 0;
    status = gRuntimeBs->AllocatePool(EfiBootServicesData, languageSize + 1, (void **)&languages);
    if (EFI_ERROR(status)) { gRuntimeFailures++; return; }
    languages[languageSize] = 0;
    status = gRuntimeString->GetLanguages(gRuntimeString, handle, languages, &languageSize);
    if (EFI_ERROR(status)) { gRuntimeBs->FreePool(languages); return; }
    status = gRuntimeBs->AllocatePool(EfiBootServicesData, RUNTIME_SOURCE_BYTES, (void **)&source);
    if (EFI_ERROR(status)) {
        gRuntimeBs->FreePool(languages);
        gRuntimeFailures++;
        return;
    }
    CHAR8 *language = languages;
    while (*language) {
        CHAR8 *end = language;
        while (*end && *end != ';') end++;
        CHAR8 separator = *end;
        *end = 0;
        for (UINTN id = 1; id <= RUNTIME_MAX_STRING_ID; id++) {
            UINTN first = gRuntimeOffsets[id], last = gRuntimeOffsets[id + 1];
            if (first == last) continue;
            UINTN sourceSize = RUNTIME_SOURCE_BYTES;
            status = RuntimeRawGetString(gRuntimeString, language, handle, (UINT16)id, source, &sourceSize, 0);
            if (EFI_ERROR(status)) continue;
            for (UINTN index = first; index < last; index++) {
                const RT_TRANSLATION *entry = &gRuntimeTranslations[index];
                if (!RuntimeTextEqual(source, entry->Source)) continue;
                RT_CHANGE *change = RuntimeFindChange(handle, (UINT16)id, language);
                BOOLEAN isNew = change == 0;
                if (isNew) {
                    UINTN length = (UINTN)(end - language);
                    status = gRuntimeBs->AllocatePool(EfiBootServicesData, sizeof(*change) + length, (void **)&change);
                    if (EFI_ERROR(status)) { gRuntimeFailures++; break; }
                    change->Handle = handle;
                    for (UINTN byte = 0; byte <= length; byte++) change->Language[byte] = language[byte];
                }
                status = gRuntimeString->SetString(gRuntimeString, handle, (UINT16)id, language, (EFI_STRING)entry->Translation, 0);
                if (EFI_ERROR(status)) {
                    gRuntimeFailures++;
                    if (isNew) gRuntimeBs->FreePool(change);
                } else {
                    // Exact-source matching makes the immutable mapping our original-text backup.
                    change->Entry = entry;
                    if (isNew) { change->Next = gRuntimeChanges; gRuntimeChanges = change; }
                    gRuntimeChanged++;
                }
                break;
            }
        }
        if (!separator) break;
        language = end + 1;
    }
    gRuntimeBs->FreePool(source);
    gRuntimeBs->FreePool(languages);
}

static void EFIAPI RuntimeProcessPending(EFI_EVENT event, void *context)
{
    (void)event;
    (void)context;
    if (gRuntimeBusy) return;
    gRuntimeBusy = TRUE;
    while (gRuntimePending) {
        RT_PENDING *pending = gRuntimePending;
        gRuntimePending = pending->Next;
        RuntimeTranslateHandle(pending->Handle);
        gRuntimeBs->FreePool(pending);
    }
    gRuntimeBusy = FALSE;
}

static EFI_STATUS EFIAPI RuntimePackageAdded(UINT8 type, CONST EFI_GUID *guid, CONST EFI_HII_PACKAGE_HEADER *package, EFI_HII_HANDLE handle, EFI_HII_DATABASE_NOTIFY_TYPE notifyType)
{
    (void)type;
    (void)guid;
    (void)package;
    (void)notifyType;
    RuntimeInvalidateOwned(handle);
    for (RT_PENDING *item = gRuntimePending; item; item = item->Next) {
        if (item->Handle == handle) return EFI_SUCCESS;
    }
    RT_PENDING *pending = 0;
    EFI_STATUS status = gRuntimeBs->AllocatePool(EfiBootServicesData, sizeof(*pending), (void **)&pending);
    if (EFI_ERROR(status)) { gRuntimeFailures++; return EFI_SUCCESS; }
    pending->Handle = handle;
    pending->Next = gRuntimePending;
    gRuntimePending = pending;
    // Database notifications run under the HII lock; SetString must run after it is released.
    gRuntimeBs->SignalEvent(gRuntimeEvent);
    return EFI_SUCCESS;
}

EFI_STATUS RuntimeHiiStop(VOID)
{
    EFI_STATUS result = EFI_SUCCESS;
    if (gRuntimeOriginalGetString && gRuntimeString->GetString == RuntimeReadGetString)
        gRuntimeString->GetString = gRuntimeOriginalGetString;
    for (UINTN index = 0; index < 2; index++) {
        if (gRuntimeNotify[index]) {
            EFI_STATUS status = gRuntimeDb->UnregisterPackageNotify(gRuntimeDb, gRuntimeNotify[index]);
            if (EFI_ERROR(status) && status != EFI_NOT_FOUND) {
                if (!EFI_ERROR(result)) result = status;
            } else gRuntimeNotify[index] = 0;
        }
    }
    if (EFI_ERROR(result)) return result;
    if (gRuntimeEvent) {
        gRuntimeBs->CloseEvent(gRuntimeEvent);
        gRuntimeEvent = 0;
    }
    while (gRuntimePending) {
        RT_PENDING *pending = gRuntimePending;
        gRuntimePending = pending->Next;
        gRuntimeBs->FreePool(pending);
    }
    while (gRuntimeOwned) RuntimeInvalidateOwned(gRuntimeOwned->Handle);
    RT_CHANGE **next = &gRuntimeChanges;
    while (*next) {
        RT_CHANGE *change = *next;
        UINTN size = gRuntimeRestoreBytes;
        EFI_STATUS status = RuntimeRawGetString(gRuntimeString, change->Language, change->Handle,
                                                change->Entry->Id, gRuntimeRestoreText, &size, 0);
        // Keep third-party updates and ignore strings or languages removed during the session.
        if (status == EFI_NOT_FOUND || status == EFI_INVALID_LANGUAGE || status == EFI_BUFFER_TOO_SMALL)
            status = EFI_SUCCESS;
        else if (!EFI_ERROR(status) && RuntimeTextEqual(gRuntimeRestoreText, change->Entry->Translation)) {
            status = gRuntimeString->SetString(gRuntimeString, change->Handle, change->Entry->Id,
                                               change->Language, (EFI_STRING)change->Entry->Source, 0);
        }
        if (EFI_ERROR(status)) {
            gRuntimeFailures++;
            if (!EFI_ERROR(result)) result = status;
            next = &change->Next;
            continue;
        }
        *next = change->Next;
        gRuntimeBs->FreePool(change);
    }
    if (gRuntimeChanges) return result;
    if (gRuntimeRestoreText) {
        gRuntimeBs->FreePool(gRuntimeRestoreText);
        gRuntimeRestoreText = 0;
    }
    gRuntimeRestoreBytes = 0;
    if (gRuntimeReadText) {
        gRuntimeBs->FreePool(gRuntimeReadText);
        gRuntimeReadText = 0;
    }
    gRuntimeOriginalGetString = 0;
    gRuntimeReadBusy = FALSE;
    return result;
}

EFI_STATUS RuntimeHiiStart(EFI_BOOT_SERVICES *bs)
{
    if (gRuntimeOriginalGetString) return EFI_ALREADY_STARTED;
    EFI_GUID databaseGuid = {0xef9fc172,0xa1b2,0x4693,{0xb3,0x27,0x6d,0x32,0xfc,0x41,0x60,0x42}};
    EFI_GUID stringGuid = {0x0fd96974,0x23aa,0x4cdc,{0xb9,0xcb,0x98,0xd1,0x77,0x50,0x32,0x2a}};
    gRuntimeBs = bs;
    EFI_STATUS status = bs->LocateProtocol(&databaseGuid, 0, (void **)&gRuntimeDb);
    if (EFI_ERROR(status)) return status;
    status = bs->LocateProtocol(&stringGuid, 0, (void **)&gRuntimeString);
    if (EFI_ERROR(status)) return status;
    // Reserve the restore scratch buffer before changing any firmware strings.
    for (UINTN index = 0; index < sizeof(gRuntimeTranslations) / sizeof(*gRuntimeTranslations); index++) {
        UINTN length = 0;
        while (gRuntimeTranslations[index].Translation[length]) length++;
        UINTN bytes = (length + 1) * sizeof(CHAR16);
        if (bytes > gRuntimeRestoreBytes) gRuntimeRestoreBytes = bytes;
    }
    status = bs->AllocatePool(EfiBootServicesData, gRuntimeRestoreBytes, (void **)&gRuntimeRestoreText);
    if (EFI_ERROR(status)) { gRuntimeRestoreBytes = 0; return status; }
    status = bs->AllocatePool(EfiBootServicesData, RUNTIME_SOURCE_BYTES, (void **)&gRuntimeReadText);
    if (EFI_ERROR(status)) { RuntimeHiiStop(); return status; }
    status = bs->CreateEvent(EVT_NOTIFY_SIGNAL, TPL_CALLBACK, RuntimeProcessPending, 0, &gRuntimeEvent);
    if (EFI_ERROR(status)) { RuntimeHiiStop(); return status; }
    status = gRuntimeDb->RegisterPackageNotify(gRuntimeDb, EFI_HII_PACKAGE_STRINGS, 0, RuntimePackageAdded, EFI_HII_DATABASE_NOTIFY_NEW_PACK, &gRuntimeNotify[0]);
    if (EFI_ERROR(status)) { RuntimeHiiStop(); return status; }
    status = gRuntimeDb->RegisterPackageNotify(gRuntimeDb, EFI_HII_PACKAGE_STRINGS, 0, RuntimePackageAdded, EFI_HII_DATABASE_NOTIFY_ADD_PACK, &gRuntimeNotify[1]);
    if (EFI_ERROR(status)) { RuntimeHiiStop(); return status; }
    UINTN handleSize = 0;
    EFI_HANDLE *handles = 0;
    status = gRuntimeDb->ListPackageLists(gRuntimeDb, 0x04, 0, &handleSize, 0);
    if (status == EFI_BUFFER_TOO_SMALL) {
        status = bs->AllocatePool(EfiBootServicesData, handleSize, (void **)&handles);
        if (!EFI_ERROR(status)) {
            status = gRuntimeDb->ListPackageLists(gRuntimeDb, 0x04, 0, &handleSize, handles);
            if (!EFI_ERROR(status)) {
                for (UINTN index = 0; index < handleSize / sizeof(*handles); index++) RuntimeTranslateHandle(handles[index]);
            }
            bs->FreePool(handles);
        }
    }
    if (status == EFI_NOT_FOUND) status = EFI_SUCCESS;
    if (EFI_ERROR(status)) RuntimeHiiStop();
    else {
        gRuntimeOriginalGetString = gRuntimeString->GetString;
        gRuntimeString->GetString = RuntimeReadGetString;
    }
    return status;
}
