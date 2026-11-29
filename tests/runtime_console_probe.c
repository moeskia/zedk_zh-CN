#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../src/efi/Zedk/Localization/RuntimeConsole.c"

const unsigned char g_simple_font_pkg[96] = {
    [0] = 96, [3] = 0x07, [6] = 2, [8] = 0x2D, [9] = 0x4E, [52] = 0x87, [53] = 0x65
};
const unsigned int g_simple_font_pkg_len = sizeof(g_simple_font_pkg);
static CHAR16 captured[128];
static CHAR16 *forwarded;
static UINTN allocations, frees, outputCalls, allocatedSize;
static BOOLEAN failAllocation, reenter;
static EFI_STATUS outputStatus;

static BOOLEAN Equal(const CHAR16 *a, const CHAR16 *b)
{
    while (*a && *a == *b) { a++; b++; }
    return *a == *b;
}

static EFI_STATUS EFIAPI Allocate(EFI_MEMORY_TYPE type, UINTN size, void **buffer)
{
    (void)type;
    if (failAllocation) return EFI_OUT_OF_RESOURCES;
    *buffer = malloc(size + 8);
    if (*buffer) memset((unsigned char *)*buffer + size, 0xA5, 8);
    allocatedSize = size;
    allocations++;
    return *buffer ? EFI_SUCCESS : EFI_OUT_OF_RESOURCES;
}

static EFI_STATUS EFIAPI Free(void *buffer)
{
    for (UINTN index = 0; index < 8; index++) assert(((unsigned char *)buffer)[allocatedSize + index] == 0xA5);
    free(buffer);
    frees++;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI Output(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *output, CHAR16 *string)
{
    outputCalls++;
    forwarded = string;
    if (!string) return EFI_INVALID_PARAMETER;
    UINTN index = 0;
    do { assert(index < sizeof(captured) / sizeof(*captured)); captured[index] = string[index]; } while (string[index++]);
    if (reenter) {
        reenter = FALSE;
        output->OutputString(output, L"\x4E2D");
    }
    return outputStatus;
}

int main(void)
{
    EFI_BOOT_SERVICES services = {0};
    EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL output = {0};
    EFI_SIMPLE_TEXT_OUTPUT_MODE mode = {0};
    services.AllocatePool = Allocate;
    services.FreePool = Free;
    output.OutputString = Output;
    output.Mode = &mode;
    assert(RuntimeConsoleStart(0, &output) == EFI_INVALID_PARAMETER);
    assert(RuntimeConsoleStart(&services, &output) == EFI_SUCCESS);
    assert(RuntimeConsoleStart(&services, &output) == EFI_ALREADY_STARTED);
    EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL errorOutput = {0};
    assert(RuntimeConsoleStart(&services, &errorOutput) == EFI_INVALID_PARAMETER);
    assert(output.OutputString != Output);
    errorOutput.OutputString = Output;
    assert(RuntimeConsoleStart(&services, &errorOutput) == EFI_SUCCESS);
    CHAR16 ascii[] = L"ASCII";
    assert(output.OutputString(&output, ascii) == EFI_SUCCESS);
    assert(forwarded == ascii && allocations == 0);
    output.OutputString(&output, L"\x2500\x2191");
    assert(allocations == 0);
    CHAR16 asciiControls[] = L"\xFFF1" L"ABC\xFFF0";
    output.OutputString(&output, asciiControls);
    assert(forwarded == asciiControls && allocations == 0);
    mode.Attribute = 0x87;
    output.OutputString(&output, ascii);
    assert(Equal(captured, L"\xFFF0" L"ASCII") && allocations == 1 && allocations == frees);
    output.OutputString(&output, L"\x2500\x2191");
    assert(Equal(captured, L"\xFFF0\x2500\x2191") && allocations == frees);
    assert(mode.Attribute == 0x87);
    mode.Attribute = 7;
    UINTN narrowAllocations = allocations;
    output.OutputString(&output, ascii);
    assert(forwarded == ascii && allocations == narrowAllocations);
    output.OutputString(&output, L"A\x4E2D" L"B\x6587");
    assert(Equal(captured, L"\xFFF0" L"A\xFFF1\x4E2D\xFFF0" L"B\xFFF1\x6587\xFFF0"));
    assert(allocatedSize == 20 && allocations == frees);
    output.OutputString(&output, L"\xFFF0\xFFF1\x4E2D\xFFF1\x6587\xFFF0");
    assert(Equal(captured, L"\xFFF1\x4E2D\x6587\xFFF0"));
    output.OutputString(&output, L"\x4E2D\r\n\x6587");
    assert(Equal(captured, L"\xFFF1\x4E2D\r\n\x6587\xFFF0"));
    output.OutputString(&output, L"\x1B[1;30;m\x4E2D");
    assert(Equal(captured, L"\x1B[1;30;m\xFFF1\x4E2D\xFFF0"));
    output.OutputString(&output, L"\x4E2D\x1B[1;30;mA");
    assert(Equal(captured, L"\xFFF1\x4E2D\x1B[1;30;m\xFFF0" L"A"));
    output.OutputString(&output, L"\x4E2D\x1B" L"7A");
    assert(Equal(captured, L"\xFFF1\x4E2D\x1B" L"7\xFFF0" L"A"));
    UINTN calls = outputCalls;
    failAllocation = TRUE;
    assert(output.OutputString(&output, L"\x4E2D") == EFI_OUT_OF_RESOURCES);
    assert(outputCalls == calls);
    failAllocation = FALSE;
    reenter = TRUE;
    UINTN previousAllocations = allocations;
    output.OutputString(&output, L"\x4E2D");
    assert(allocations == previousAllocations + 1 && outputCalls == calls + 2);
    assert(Equal(captured, L"\x4E2D") && allocations == frees);
    outputStatus = EFI_WARN_UNKNOWN_GLYPH;
    assert(output.OutputString(&output, L"\x4E2D") == EFI_WARN_UNKNOWN_GLYPH);
    assert(output.OutputString(&output, 0) == EFI_INVALID_PARAMETER);
    RuntimeConsoleStop();
    assert(output.OutputString == Output);
    assert(errorOutput.OutputString == Output);
    RuntimeConsoleStop();
    puts("RUNTIME CONSOLE ALL PASS");
    return 0;
}
