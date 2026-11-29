#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../src/efi/Zedk/Localization/RuntimeHii.c"

static CHAR16 current[2][2][1024];
static const CHAR16 *original[] = {L"RAM Disk Configuration", L"Press <Enter> to add/remove RAM disks."};
static UINTN allocations, frees, writes;
static BOOLEAN failBackup, failWrite, removed;
static EFI_STATUS readStatus[2][2];

static UINTN TextBytes(const CHAR16 *text)
{
    UINTN length = 0;
    while (text[length]) length++;
    return (length + 1) * sizeof(CHAR16);
}

static EFI_STATUS EFIAPI Allocate(EFI_MEMORY_TYPE type, UINTN size, void **buffer)
{
    (void)type;
    if (failBackup && size == sizeof(RT_CHANGE) + 5) return EFI_OUT_OF_RESOURCES;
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

static EFI_STATUS EFIAPI GetLanguages(const void *self, EFI_HANDLE handle, CHAR8 *buffer, UINTN *size)
{
    (void)self; (void)handle;
    const char languages[] = "en-US;fr-FR";
    if (removed) return EFI_NOT_FOUND;
    if (*size < sizeof(languages)) { *size = sizeof(languages); return EFI_BUFFER_TOO_SMALL; }
    memcpy(buffer, languages, sizeof(languages));
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI GetString(const void *self, const CHAR8 *language, EFI_HANDLE handle, UINT16 id,
                                     CHAR16 *buffer, UINTN *size, void **font)
{
    (void)self; (void)handle; (void)font;
    if (removed || id < 2 || id > 3) return EFI_NOT_FOUND;
    UINTN lang = strcmp((const char *)language, "en-US") != 0;
    if (EFI_ERROR(readStatus[lang][id - 2])) return readStatus[lang][id - 2];
    UINTN bytes = TextBytes(current[lang][id - 2]);
    if (*size < bytes) { *size = bytes; return EFI_BUFFER_TOO_SMALL; }
    memcpy(buffer, current[lang][id - 2], bytes);
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI SetString(const void *self, EFI_HANDLE handle, UINT16 id, const CHAR8 *language,
                                     const CHAR16 *text, const void *font)
{
    (void)self; (void)handle; (void)font;
    assert(!removed && id >= 2 && id <= 3);
    UINTN lang = strcmp((const char *)language, "en-US") != 0;
    UINTN bytes = TextBytes(text);
    assert(bytes <= sizeof(current[lang][id - 2]));
    writes++;
    if (failWrite) return EFI_DEVICE_ERROR;
    memcpy(current[lang][id - 2], text, bytes);
    return EFI_SUCCESS;
}

static void Reset(void)
{
    assert(allocations == frees && !gRuntimeChanges && !gRuntimeRestoreText);
    failBackup = failWrite = removed = FALSE;
    memset(readStatus, 0, sizeof(readStatus));
    writes = 0;
    for (UINTN lang = 0; lang < 2; lang++)
        for (UINTN id = 0; id < 2; id++) memcpy(current[lang][id], original[id], TextBytes(original[id]));
    gRuntimeRestoreBytes = 1024;
    assert(Allocate(EfiBootServicesData, gRuntimeRestoreBytes, (void **)&gRuntimeRestoreText) == EFI_SUCCESS);
}

static UINTN BackupCount(void)
{
    UINTN count = 0;
    for (RT_CHANGE *change = gRuntimeChanges; change; change = change->Next) count++;
    return count;
}

int main(void)
{
    (void)RuntimeHiiStart;
    EFI_BOOT_SERVICES services = {0};
    EFI_HII_STRING_PROTOCOL strings = {0};
    services.AllocatePool = Allocate; services.FreePool = Free;
    strings.GetLanguages = GetLanguages; strings.GetString = GetString; strings.SetString = SetString;
    gRuntimeBs = &services; gRuntimeString = &strings;
    Reset();
    RuntimeTranslateHandle((EFI_HANDLE)1);
    assert(writes == 4 && BackupCount() == 4);
    RuntimeTranslateHandle((EFI_HANDLE)1);
    assert(writes == 4 && BackupCount() == 4);
    memcpy(current[0][0], L"EXTERNAL UPDATE", sizeof(L"EXTERNAL UPDATE"));
    memcpy(current[1][0], original[0], TextBytes(original[0]));
    RuntimeTranslateHandle((EFI_HANDLE)1);
    assert(writes == 5 && BackupCount() == 4);
    assert(RuntimeHiiStop() == EFI_SUCCESS);
    assert(RuntimeTextEqual(current[0][0], L"EXTERNAL UPDATE"));
    assert(RuntimeTextEqual(current[1][0], original[0]));
    for (UINTN lang = 0; lang < 2; lang++) assert(RuntimeTextEqual(current[lang][1], original[1]));
    Reset();
    failBackup = TRUE;
    RuntimeTranslateHandle((EFI_HANDLE)1);
    assert(writes == 0 && BackupCount() == 0);
    assert(RuntimeHiiStop() == EFI_SUCCESS);
    Reset();
    failWrite = TRUE;
    RuntimeTranslateHandle((EFI_HANDLE)1);
    assert(writes == 4 && BackupCount() == 0);
    assert(RuntimeHiiStop() == EFI_SUCCESS);
    Reset();
    RuntimeTranslateHandle((EFI_HANDLE)1);
    assert(writes == 4 && BackupCount() == 4);
    UINTN failures = gRuntimeFailures;
    failWrite = TRUE;
    assert(RuntimeHiiStop() == EFI_DEVICE_ERROR);
    assert(writes == 8 && gRuntimeFailures == failures + 4 && BackupCount() == 4);
    assert(allocations > frees && gRuntimeRestoreText);
    for (UINTN lang = 0; lang < 2; lang++)
        for (UINTN id = 0; id < 2; id++) assert(!RuntimeTextEqual(current[lang][id], original[id]));
    failWrite = FALSE;
    assert(RuntimeHiiStop() == EFI_SUCCESS && writes == 12 && allocations == frees);
    const EFI_STATUS readFailures[] = {EFI_OUT_OF_RESOURCES, EFI_DEVICE_ERROR, EFI_INVALID_PARAMETER};
    for (UINTN index = 0; index < sizeof(readFailures) / sizeof(*readFailures); index++) {
        Reset();
        RuntimeTranslateHandle((EFI_HANDLE)1);
        assert(writes == 4 && BackupCount() == 4);
        failures = gRuntimeFailures;
        // Backups are restored in reverse order: fr-FR/id3, fr-FR/id2, then en-US.
        readStatus[1][1] = readFailures[index];
        readStatus[1][0] = index ? EFI_OUT_OF_RESOURCES : EFI_DEVICE_ERROR;
        assert(RuntimeHiiStop() == readFailures[index]);
        assert(writes == 6 && gRuntimeFailures == failures + 2 && BackupCount() == 2);
        for (UINTN id = 0; id < 2; id++) {
            assert(RuntimeTextEqual(current[0][id], original[id]));
            assert(!RuntimeTextEqual(current[1][id], original[id]));
        }
        assert(allocations > frees && gRuntimeRestoreText);
        memset(readStatus, 0, sizeof(readStatus));
        assert(RuntimeHiiStop() == EFI_SUCCESS && writes == 8 && gRuntimeFailures == failures + 2);
        assert(allocations == frees && !gRuntimeRestoreText);
    }
    Reset();
    RuntimeTranslateHandle((EFI_HANDLE)1);
    assert(writes == 4 && BackupCount() == 4);
    failures = gRuntimeFailures;
    readStatus[1][1] = EFI_INVALID_LANGUAGE;
    for (UINTN unit = 0; unit < 600; unit++) current[0][0][unit] = 'X';
    current[0][0][600] = 0;
    assert(TextBytes(current[0][0]) > gRuntimeRestoreBytes);
    assert(RuntimeHiiStop() == EFI_SUCCESS && writes == 6 && gRuntimeFailures == failures);
    assert(!RuntimeTextEqual(current[1][1], original[1]));
    assert(RuntimeTextEqual(current[1][0], original[0]) && RuntimeTextEqual(current[0][1], original[1]));
    for (UINTN unit = 0; unit < 600; unit++) assert(current[0][0][unit] == 'X');
    assert(current[0][0][600] == 0 && allocations == frees && !gRuntimeChanges && !gRuntimeRestoreText);
    assert(RuntimeHiiStop() == EFI_SUCCESS && writes == 6 && gRuntimeFailures == failures);
    Reset();
    RuntimeTranslateHandle((EFI_HANDLE)1);
    removed = TRUE;
    assert(RuntimeHiiStop() == EFI_SUCCESS);
    assert(writes == 4 && allocations == frees && !gRuntimeChanges && !gRuntimeRestoreText);
    assert(RuntimeHiiStop() == EFI_SUCCESS);
    puts("RUNTIME HII RESTORE ALL PASS");
    return 0;
}
