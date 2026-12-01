#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../src/efi/Zedk/Localization/RuntimeHii.c"

static CHAR16 current[RUNTIME_SOURCE_BYTES + 32];
static UINT16 currentId = 60000;
static EFI_HII_STRING_PROTOCOL strings;
static EFI_HII_DATABASE_PROTOCOL database;
static UINTN allocations, frees, failSize, rawReads, writes;
static BOOLEAN failFont, reenter, changeOnFont, nativeLanguage, failUnregister;
static const CHAR16 *nativeValue;
static UINTN nativeFault, nativeFontReads;

static UINTN TextBytes(const CHAR16 *text)
{
    UINTN length = 0;
    while (text[length]) length++;
    return (length + 1) * sizeof(CHAR16);
}

static EFI_STATUS EFIAPI Allocate(EFI_MEMORY_TYPE type, UINTN size, void **buffer)
{
    (void)type;
    if (failSize && size == failSize) return EFI_OUT_OF_RESOURCES;
    UINTN *block = malloc(sizeof(*block) + size + 8);
    if (!block) return EFI_OUT_OF_RESOURCES;
    *block = size;
    *buffer = block + 1;
    memset((UINT8 *)*buffer + size, 0xA5, 8);
    allocations++;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI Free(void *buffer)
{
    UINTN *block = (UINTN *)buffer - 1;
    for (UINTN index = 0; index < 8; index++) assert(((UINT8 *)buffer)[*block + index] == 0xA5);
    free(block);
    frees++;
    return EFI_SUCCESS;
}

static void EFIAPI Copy(void *to, void *from, UINTN size) { memcpy(to, from, size); }

static EFI_STATUS EFIAPI Read(const void *self, const CHAR8 *language, EFI_HANDLE handle, UINT16 id,
                              CHAR16 *text, UINTN *size, void **font)
{
    rawReads++;
    if (!self || !language || !handle || !id || !size || (!text && *size)) return EFI_INVALID_PARAMETER;
    if (nativeLanguage && !strcmp((const char *)language, "zh-CN")) {
        const CHAR16 native[] = L"\xFFF1\x4e2d\x6587\xFFF0";
        const CHAR16 *value = nativeValue ? nativeValue : native;
        UINTN required = TextBytes(value);
        if (!*size && nativeFault <= 2 && nativeFault) {
            *size = nativeFault == 1 ? 3 : 0;
            return EFI_BUFFER_TOO_SMALL;
        }
        if (*size < required) { *size = required; return EFI_BUFFER_TOO_SMALL; }
        if (font) {
            nativeFontReads++;
            EFI_STATUS status = Allocate(EfiBootServicesData, 32, font);
            if (EFI_ERROR(status)) return status;
            if (failFont) return EFI_OUT_OF_RESOURCES;
        }
        memcpy(text, value, required);
        *size = required;
        if (nativeFault == 3) *size = required - 1;
        if (nativeFault == 4) *size = required + sizeof(CHAR16);
        if (nativeFault == 5) text[required / sizeof(CHAR16) - 1] = 'X';
        return EFI_SUCCESS;
    }
    if (strcmp((const char *)language, "en-US")) return EFI_INVALID_LANGUAGE;
    if (id != currentId) return EFI_NOT_FOUND;
    if (reenter) {
        reenter = FALSE;
        CHAR16 nested[128];
        UINTN nestedSize = sizeof(nested);
        assert(strings.GetString(self, language, handle, id, nested, &nestedSize, 0) == EFI_SUCCESS);
        assert(RuntimeTextEqual(nested, current));
    }
    if (font && changeOnFont) {
        changeOnFont = FALSE;
        memcpy(current, L"CHANGED DURING FONT READ", sizeof(L"CHANGED DURING FONT READ"));
    }
    UINTN required = TextBytes(current);
    if (*size < required) { *size = required; return EFI_BUFFER_TOO_SMALL; }
    if (font) {
        EFI_STATUS status = Allocate(EfiBootServicesData, 32, font);
        if (EFI_ERROR(status)) return status;
        if (failFont) return EFI_OUT_OF_RESOURCES;
    }
    memcpy(text, current, required);
    *size = required;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI Set(const void *self, EFI_HANDLE handle, UINT16 id, const CHAR8 *language,
                             const CHAR16 *text, const void *font)
{
    (void)self; (void)handle; (void)language; (void)font;
    assert(id == currentId && TextBytes(text) <= sizeof(current));
    memcpy(current, text, TextBytes(text));
    writes++;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI New(const void *self, EFI_HANDLE handle, UINT16 *id, const CHAR8 *language,
                             const CHAR16 *name, const CHAR16 *text, const void *font)
{
    (void)name;
    currentId++;
    *id = currentId;
    return Set(self, handle, *id, language, text, font);
}

static EFI_STATUS EFIAPI Languages(const void *self, EFI_HANDLE handle, CHAR8 *text, UINTN *size)
{
    (void)self; (void)handle; (void)text; (void)size;
    return EFI_NOT_FOUND;
}

static EFI_STATUS EFIAPI Locate(EFI_GUID *guid, void *registration, void **protocol)
{
    (void)registration;
    *protocol = guid->Data1 == 0xef9fc172 ? (void *)&database : (void *)&strings;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI Lists(const void *self, UINT8 type, const EFI_GUID *guid, UINTN *size, EFI_HANDLE *handles)
{
    (void)self; (void)type; (void)guid; (void)size; (void)handles;
    return EFI_NOT_FOUND;
}

static EFI_STATUS EFIAPI Register(const void *self, UINT8 type, const EFI_GUID *guid, EFI_HII_DATABASE_NOTIFY callback,
                                  UINTN event, EFI_HANDLE *handle)
{
    (void)self; (void)type; (void)guid; (void)callback;
    *handle = (EFI_HANDLE)event;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI Unregister(const void *self, EFI_HANDLE handle)
{
    (void)self; (void)handle;
    if (failUnregister) { failUnregister = FALSE; return EFI_ACCESS_DENIED; }
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI Event(UINT32 type, EFI_TPL tpl, EFI_EVENT_NOTIFY callback, void *context, EFI_EVENT *event)
{
    (void)type; (void)tpl; (void)callback; (void)context;
    *event = (EFI_EVENT)1;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI Close(EFI_EVENT event) { (void)event; return EFI_SUCCESS; }

static EFI_STATUS EFIAPI LaterRead(const void *self, const CHAR8 *language, EFI_HANDLE handle, UINT16 id,
                                   CHAR16 *text, UINTN *size, void **font)
{
    return Read(self, language, handle, id, text, size, font);
}

static void Source(UINT16 id, const CHAR16 *source)
{
    assert(TextBytes(source) <= sizeof(current));
    currentId = id;
    memcpy(current, source, TextBytes(source));
}

static void CheckRead(const CHAR16 *expected)
{
    void *font = (void *)0xAABB;
    UINTN before = allocations - frees;
    UINTN required = 0;
    assert(strings.GetString(&strings, (const CHAR8 *)"en-US", (EFI_HANDLE)1, currentId, 0, &required, &font) == EFI_BUFFER_TOO_SMALL);
    assert(required == TextBytes(expected) && font == (void *)0xAABB);
    CHAR16 *result = 0;
    assert(Allocate(EfiBootServicesData, required, (void **)&result) == EFI_SUCCESS);
    UINTN size = required;
    assert(strings.GetString(&strings, (const CHAR8 *)"en-US", (EFI_HANDLE)1, currentId, result, &size, &font) == EFI_SUCCESS);
    assert(size == required && RuntimeTextEqual(result, expected));
    assert(font != 0 && font != (void *)0xAABB);
    Free(font);
    Free(result);
    assert(allocations - frees == before);
}

int main(void)
{
    EFI_BOOT_SERVICES bs = {0};
    bs.AllocatePool = Allocate; bs.FreePool = Free; bs.CopyMem = Copy; bs.LocateProtocol = Locate;
    bs.CreateEvent = Event; bs.CloseEvent = Close;
    strings.GetString = Read; strings.SetString = Set; strings.GetLanguages = Languages; strings.NewString = (void *)New;
    database.ListPackageLists = Lists; database.RegisterPackageNotify = Register; database.UnregisterPackageNotify = Unregister;
    failSize = RUNTIME_SOURCE_BYTES;
    assert(RuntimeHiiStart(&bs) == EFI_OUT_OF_RESOURCES);
    assert(strings.GetString == Read && allocations == frees && !gRuntimeReadText);
    failSize = 0;
    assert(RuntimeHiiStart(&bs) == EFI_SUCCESS);
    assert(strings.GetString == RuntimeReadGetString);
    assert(RuntimeHiiStart(&bs) == EFI_ALREADY_STARTED);

    Source(60000, L"RAM Disk Configuration");
    const RT_TRANSLATION *ram = RuntimeLookupText(currentId, current);
    assert(ram && TextBytes(ram->Translation) < TextBytes(current));
    CheckRead(ram->Translation);
    Source(57, L":");
    const RT_TRANSLATION *colon = RuntimeLookupText(currentId, current);
    assert(colon && colon->Translation[0] == 0xFF1A && colon->Translation[1] == 0);
    CheckRead(colon->Translation);
    CHAR16 untouched[8];
    memset(untouched, 0x44, sizeof(untouched));
    UINTN tooSmall = TextBytes(current) - sizeof(CHAR16), before = allocations - frees;
    UINTN allocationsBefore = allocations, readsBefore = rawReads;
    void *font = (void *)0xAABB;
    failFont = TRUE;
    assert(strings.GetString(&strings, (const CHAR8 *)"en-US", (EFI_HANDLE)1, currentId, untouched, &tooSmall, &font) == EFI_BUFFER_TOO_SMALL);
    assert(tooSmall == TextBytes(colon->Translation) && untouched[0] == 0x4444 && font == (void *)0xAABB);
    assert(allocations - frees == before && allocations == allocationsBefore && rawReads == readsBefore + 1);
    failFont = FALSE;

    Source(60000, L"Confirm"); assert(!RuntimeLookupText(currentId, current)); CheckRead(current);
    Source(60000, L"English"); assert(!RuntimeLookupText(currentId, current)); CheckRead(current);
    Source(60000, L"Standard English"); assert(!RuntimeLookupText(currentId, current)); CheckRead(current);
    Source(60000, L"RAM Disk Configuration "); assert(!RuntimeLookupText(currentId, current)); CheckRead(current);
    Source(60000, L"ram Disk Configuration"); assert(!RuntimeLookupText(currentId, current)); CheckRead(current);
    for (UINTN index = 0; index < RUNTIME_SOURCE_BYTES / 2 + 5; index++) current[index] = 'X';
    current[RUNTIME_SOURCE_BYTES / 2 + 5] = 0;
    CheckRead(current);

    const RT_TRANSLATION *multiline = 0;
    for (UINTN index = 0; index < RUNTIME_SOURCE_COUNT && !multiline; index++) {
        const RT_TRANSLATION *candidate = &gRuntimeTranslations[gRuntimeSourceIndex[index]];
        for (UINTN unit = 0; candidate->Source[unit]; unit++)
            if (candidate->Source[unit] == '\r' || candidate->Source[unit] == '\n') { multiline = candidate; break; }
    }
    assert(multiline);
    for (UINTN style = 0; style < 3; style++) {
        const CHAR16 *text = multiline->Source;
        UINTN position = 0;
        while (*text) {
            CHAR16 unit = RuntimeSourceUnit(&text);
            if (unit == '\n') {
                if (style) current[position++] = '\r';
                if (style != 2) current[position++] = '\n';
            } else current[position++] = unit;
        }
        current[position] = 0; currentId = 60000;
        CheckRead(multiline->Translation);
        assert(!RuntimeCompareSource(current, multiline->Source));
    }
    for (UINTN index = 0; index < RUNTIME_SOURCE_COUNT; index++) {
        const RT_TRANSLATION *entry = &gRuntimeTranslations[gRuntimeSourceIndex[index]];
        Source(65535, entry->Source);
        CheckRead(entry->Translation);
        assert(RuntimeTextEqual(current, entry->Source));
        if (index) assert(RuntimeCompareSource(gRuntimeTranslations[gRuntimeSourceIndex[index - 1]].Source, entry->Source) < 0);
    }
    currentId = 60000;

    UINT16 created = 0;
    assert(New(&strings, (EFI_HANDLE)1, &created, (const CHAR8 *)"en-US", 0, L"RAM Disk Configuration", 0) == EFI_SUCCESS);
    assert(created > 1270);
    CheckRead(ram->Translation);
    assert(Set(&strings, (EFI_HANDLE)1, created, (const CHAR8 *)"en-US", L"UNMATCHED LIVE VALUE", 0) == EFI_SUCCESS);
    CheckRead(current);
    assert(Set(&strings, (EFI_HANDLE)1, created, (const CHAR8 *)"en-US", L"RAM Disk Configuration", 0) == EFI_SUCCESS);
    CheckRead(ram->Translation);
    assert(RuntimeTextEqual(current, L"RAM Disk Configuration") && writes == 3);

    UINTN size = sizeof(untouched);
    assert(strings.GetString(&strings, (const CHAR8 *)"xx", (EFI_HANDLE)1, currentId, untouched, &size, &font) == EFI_INVALID_LANGUAGE);
    assert(font == (void *)0xAABB);
    assert(strings.GetString(&strings, (const CHAR8 *)"en-US", (EFI_HANDLE)1, 0, untouched, &size, &font) == EFI_INVALID_PARAMETER);
    assert(strings.GetString(&strings, (const CHAR8 *)"en-US", (EFI_HANDLE)1, 65535, untouched, &size, &font) == EFI_NOT_FOUND);
    assert(strings.GetString(0, (const CHAR8 *)"en-US", (EFI_HANDLE)1, currentId, untouched, &size, &font) == EFI_INVALID_PARAMETER);
    assert(strings.GetString(&strings, 0, (EFI_HANDLE)1, currentId, untouched, &size, &font) == EFI_INVALID_PARAMETER);
    assert(strings.GetString(&strings, (const CHAR8 *)"en-US", 0, currentId, untouched, &size, &font) == EFI_INVALID_PARAMETER);
    assert(strings.GetString(&strings, (const CHAR8 *)"en-US", (EFI_HANDLE)1, currentId, untouched, 0, &font) == EFI_INVALID_PARAMETER);
    assert(strings.GetString(&strings, (const CHAR8 *)"en-US", (EFI_HANDLE)1, currentId, 0, &size, &font) == EFI_INVALID_PARAMETER);
    assert(font == (void *)0xAABB);
    CHAR16 output[128]; size = sizeof(output); failFont = TRUE;
    before = allocations - frees;
    assert(strings.GetString(&strings, (const CHAR8 *)"en-US", (EFI_HANDLE)1, currentId, output, &size, &font) == EFI_OUT_OF_RESOURCES);
    assert(font == (void *)0xAABB && allocations - frees == before);
    failFont = FALSE; changeOnFont = TRUE; size = sizeof(output);
    assert(strings.GetString(&strings, (const CHAR8 *)"en-US", (EFI_HANDLE)1, currentId, output, &size, &font) == EFI_SUCCESS);
    assert(!changeOnFont && RuntimeTextEqual(output, L"CHANGED DURING FONT READ") && font != (void *)0xAABB);
    Free(font); font = (void *)0xAABB;
    assert(allocations - frees == before);
    Source(currentId, L"RAM Disk Configuration");
    reenter = TRUE;
    CheckRead(ram->Translation);
    assert(!reenter && rawReads > 0);
    assert(RuntimeHiiStop() == EFI_SUCCESS);
    assert(strings.GetString == Read && !gRuntimeOriginalGetString && !gRuntimeReadText && allocations == frees);
    CheckRead(current);
    assert(RuntimeHiiStart(&bs) == EFI_SUCCESS);
    strings.GetString = LaterRead;
    assert(RuntimeHiiStop() == EFI_SUCCESS);
    assert(strings.GetString == LaterRead && !gRuntimeOriginalGetString && !gRuntimeReadText && allocations == frees);
    CheckRead(current);
    assert(RuntimeHiiStart(&bs) == EFI_SUCCESS);
    assert(gRuntimeOriginalGetString == LaterRead);
    CheckRead(ram->Translation);
    RT_OWNED *owned;
    assert(Allocate(EfiBootServicesData, sizeof(*owned), (void **)&owned) == EFI_SUCCESS);
    owned->Handle = (EFI_HANDLE)1; owned->Owned = TRUE; owned->PackageGuidValid = FALSE;
    owned->Next = gRuntimeOwned; gRuntimeOwned = owned;
    nativeLanguage = TRUE;
    size = 0;
    assert(strings.GetString(&strings, (const CHAR8 *)"en-US", (EFI_HANDLE)1, currentId, NULL, &size, NULL) == EFI_BUFFER_TOO_SMALL);
    assert(size == 6);
    size = sizeof(output);
    assert(strings.GetString(&strings, (const CHAR8 *)"en-US", (EFI_HANDLE)1, currentId, output, &size, NULL) == EFI_SUCCESS);
    assert(size == 6 && RuntimeTextEqual(output, L"\x4e2d\x6587"));
    CheckRead(L"\x4e2d\x6587");
    before = allocations - frees;
    font = (void *)0xAABB;
    failFont = TRUE;
    UINTN fontReadsBefore = nativeFontReads;
    size = 0;
    assert(strings.GetString(&strings, (const CHAR8 *)"en-US", (EFI_HANDLE)1, currentId, NULL, &size, &font) == EFI_BUFFER_TOO_SMALL);
    assert(size == 6 && font == (void *)0xAABB && nativeFontReads == fontReadsBefore);
    output[0] = 0x4444;
    size = 4;
    assert(strings.GetString(&strings, (const CHAR8 *)"en-US", (EFI_HANDLE)1, currentId, output, &size, &font) == EFI_BUFFER_TOO_SMALL);
    assert(size == 6 && output[0] == 0x4444 && font == (void *)0xAABB && nativeFontReads == fontReadsBefore);
    size = sizeof(output);
    assert(strings.GetString(&strings, (const CHAR8 *)"en-US", (EFI_HANDLE)1, currentId, output, &size, &font) == EFI_OUT_OF_RESOURCES);
    assert(output[0] == 0x4444 && font == (void *)0xAABB && allocations - frees == before);
    failFont = FALSE;
    for (nativeFault = 1; nativeFault <= 5; nativeFault++) {
        size = sizeof(output);
        assert(strings.GetString(&strings, (const CHAR8 *)"en-US", (EFI_HANDLE)1, currentId, output, &size, &font) == EFI_COMPROMISED_DATA);
        assert(output[0] == 0x4444 && font == (void *)0xAABB && allocations - frees == before);
    }
    nativeFault = 0;
    CHAR16 longNative[RUNTIME_SOURCE_BYTES / sizeof(CHAR16) + 8];
    CHAR16 longOutput[sizeof(longNative) / sizeof(*longNative)];
    UINTN longUnits = sizeof(longNative) / sizeof(*longNative);
    for (UINTN index = 0; index < longUnits; index++) longNative[index] = 0x4E2D;
    longNative[0] = 0xFFF1; longNative[longUnits - 2] = 0xFFF0; longNative[longUnits - 1] = 0;
    nativeValue = longNative;
    size = 0;
    assert(strings.GetString(&strings, (const CHAR8 *)"en-US", (EFI_HANDLE)1, currentId, NULL, &size, NULL) == EFI_BUFFER_TOO_SMALL);
    assert(size == sizeof(longNative) - 2 * sizeof(CHAR16) && size > RUNTIME_SOURCE_BYTES);
    size = sizeof(longOutput);
    assert(strings.GetString(&strings, (const CHAR8 *)"en-US", (EFI_HANDLE)1, currentId, longOutput, &size, NULL) == EFI_SUCCESS);
    assert(size == sizeof(longNative) - 2 * sizeof(CHAR16) && TextBytes(longOutput) == size);
    for (UINTN index = 0; index < longUnits - 3; index++) assert(longOutput[index] == 0x4E2D);
    assert(allocations - frees == before);
    nativeValue = NULL;
    nativeLanguage = FALSE;
    CheckRead(ram->Translation);
    failUnregister = TRUE;
    assert(RuntimeHiiStop() == EFI_ACCESS_DENIED && gRuntimeNotify[0] && gRuntimeReadText);
    assert(RuntimeHiiStop() == EFI_SUCCESS);
    assert(strings.GetString == LaterRead && allocations == frees);
    puts("RUNTIME HII READ ALL PASS");
    return 0;
}
