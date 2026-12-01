#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "../src/efi/Zedk/Localization/RuntimeConsole.c"

static CHAR16 captured[256];
static UINTN capturedLength, outputCalls, allocations, frees, lastAllocatedSize;
static void *allocationPointers[16];
static UINTN allocationSizes[16];
static BOOLEAN failAllocation, reenter, nativeWideAdvance, markerObserved, scrollObserved, warnWide;
static BOOLEAN attributeReset, cursorError, cursorUnmoved;
static EFI_STATUS outputStatus;
static UINTN columns = 8, rows = 3;
static EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *activeOutput;

const unsigned char g_simple_font_pkg[96] = {
    [0] = 96, [3] = 0x07, [6] = 2, [8] = 0x2D, [9] = 0x4E, [52] = 0x87, [53] = 0x65
};
const unsigned int g_simple_font_pkg_len = sizeof(g_simple_font_pkg);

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
    if (*buffer) {
        UINTN index;
        for (index = 0; index < sizeof(allocationPointers) / sizeof(*allocationPointers); index++)
            if (!allocationPointers[index]) break;
        assert(index < sizeof(allocationPointers) / sizeof(*allocationPointers));
        allocationPointers[index] = *buffer;
        allocationSizes[index] = size;
        lastAllocatedSize = size;
    }
    allocations++;
    return *buffer ? EFI_SUCCESS : EFI_OUT_OF_RESOURCES;
}

static EFI_STATUS EFIAPI Free(void *buffer)
{
    UINTN slot;
    for (slot = 0; slot < sizeof(allocationPointers) / sizeof(*allocationPointers); slot++)
        if (allocationPointers[slot] == buffer) break;
    assert(slot < sizeof(allocationPointers) / sizeof(*allocationPointers));
    for (UINTN index = 0; index < 8; index++) assert(((unsigned char *)buffer)[allocationSizes[slot] + index] == 0xA5);
    allocationPointers[slot] = NULL;
    free(buffer);
    frees++;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI QueryMode(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *output, UINTN mode, UINTN *cols, UINTN *lines)
{
    (void)output;
    (void)mode;
    *cols = columns;
    *lines = rows;
    return EFI_SUCCESS;
}

static EFI_STATUS EFIAPI SetCursorPosition(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *output, UINTN col, UINTN row)
{
    assert(col < columns && row < rows);
    if (cursorError && cursorUnmoved && col == 80) return EFI_UNSUPPORTED;
    output->Mode->CursorColumn = (INT32)col;
    output->Mode->CursorRow = (INT32)row;
    return cursorError && col == 80 ? EFI_UNSUPPORTED : EFI_SUCCESS;
}

static EFI_STATUS EFIAPI SetAttribute(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *output, UINTN attribute)
{
    assert(!(attribute & 0x80));
    output->Mode->Attribute = (INT32)attribute;
    attributeReset = TRUE;
    return EFI_SUCCESS;
}

static void Advance(UINTN width)
{
    UINTN next = (UINTN)activeOutput->Mode->CursorColumn + width;
    if (next >= columns) {
        activeOutput->Mode->CursorColumn = 0;
        if ((UINTN)activeOutput->Mode->CursorRow + 1 < rows) activeOutput->Mode->CursorRow++;
        else scrollObserved = TRUE;
    } else activeOutput->Mode->CursorColumn = (INT32)next;
}

static EFI_STATUS EFIAPI Output(EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *output, CHAR16 *string)
{
    outputCalls++;
    activeOutput = output;
    if (!string) return EFI_INVALID_PARAMETER;
    EFI_STATUS status = outputStatus;
    for (UINTN index = 0; string[index]; index++) {
        CHAR16 ch = string[index];
        if (warnWide && (ch == 0x4E2D || ch == 0x6587)) status = EFI_WARN_UNKNOWN_GLYPH;
        assert(capturedLength + 1 < sizeof(captured) / sizeof(*captured));
        captured[capturedLength++] = ch;
        captured[capturedLength] = 0;
        if (ch == 0xFFF0 || ch == 0xFFF1) {
            markerObserved = TRUE;
            continue;
        }
        if (ch == CHAR_CARRIAGE_RETURN) output->Mode->CursorColumn = 0;
        else if (ch == CHAR_LINEFEED) {
            if ((UINTN)output->Mode->CursorRow + 1 < rows) output->Mode->CursorRow++;
            else scrollObserved = TRUE;
        } else if (ch >= 0x20) {
            Advance(nativeWideAdvance && (ch == 0x4E2D || ch == 0x6587) ? 2 : 1);
        }
    }
    if (reenter) {
        reenter = FALSE;
        output->Mode->Attribute |= 0x80;
        output->OutputString(output, L"\xFFF0 ");
    }
    return status;
}

static void ResetCapture(void)
{
    capturedLength = 0;
    captured[0] = 0;
    markerObserved = FALSE;
    scrollObserved = FALSE;
}

int main(void)
{
    EFI_BOOT_SERVICES services = {0};
    EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL output = {0};
    EFI_SIMPLE_TEXT_OUTPUT_MODE mode = {0};
    services.AllocatePool = Allocate;
    services.FreePool = Free;
    output.OutputString = Output;
    output.QueryMode = QueryMode;
    output.SetCursorPosition = SetCursorPosition;
    output.SetAttribute = SetAttribute;
    output.Mode = &mode;
    assert(RuntimeConsoleStart(0, &output) == EFI_INVALID_PARAMETER);
    assert(RuntimeConsoleStart(&services, &output) == EFI_SUCCESS);
    assert(RuntimeConsoleStart(&services, &output) == EFI_ALREADY_STARTED);
    EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL errorOutput = {0};
    assert(RuntimeConsoleStart(&services, &errorOutput) == EFI_INVALID_PARAMETER);
    assert(output.OutputString != Output);

    CHAR16 ascii[] = L"ASCII";
    ResetCapture();
    assert(output.OutputString(&output, ascii) == EFI_SUCCESS);
    assert(Equal(captured, ascii) && allocations == 0 && output.Mode->CursorColumn == 5);

    ResetCapture();
    output.Mode->CursorColumn = 0;
    output.OutputString(&output, L"\x2500\x2191");
    assert(Equal(captured, L"\x2500\x2191") && allocations == 0);

    ResetCapture();
    output.Mode->CursorColumn = 0;
    output.OutputString(&output, L"\xFFF1" L"ABC\xFFF0");
    assert(Equal(captured, L"ABC") && !markerObserved && allocations == 1 && allocations == frees);

    ResetCapture();
    output.Mode->Attribute = 0x87;
    output.Mode->CursorColumn = 0;
    output.OutputString(&output, ascii);
    assert(Equal(captured, ascii) && output.Mode->Attribute == 7 && attributeReset);

    ResetCapture();
    output.Mode->CursorColumn = 0;
    output.Mode->CursorRow = 0;
    output.OutputString(&output, L"A\x4E2D" L"B\x6587");
    assert(Equal(captured, L"A\x4E2D" L"B\x6587") && !markerObserved && output.Mode->CursorColumn == 6);
    assert(allocations == frees);

    nativeWideAdvance = TRUE;
    ResetCapture();
    output.Mode->CursorColumn = 0;
    output.Mode->CursorRow = 0;
    output.OutputString(&output, L"A\x4E2D" L"B\x6587");
    assert(Equal(captured, L"A\x4E2D" L"B\x6587") && output.Mode->CursorColumn == 6);
    nativeWideAdvance = FALSE;

    CHAR16 sevenWide[] = L"\x4E2D\x6587\x4E2D\x6587\x4E2D\x6587\x4E2D";
    columns = 100;
    rows = 31;
    cursorError = TRUE;
    ResetCapture();
    output.Mode->CursorColumn = 70;
    output.Mode->CursorRow = 1;
    assert(output.OutputString(&output, sevenWide) == EFI_SUCCESS);
    assert(Equal(captured, sevenWide) && output.Mode->CursorColumn == 84 && output.Mode->CursorRow == 1);
    assert(allocations == frees);

    cursorUnmoved = TRUE;
    ResetCapture();
    output.Mode->CursorColumn = 70;
    output.Mode->CursorRow = 1;
    assert(output.OutputString(&output, sevenWide) == EFI_UNSUPPORTED);
    assert(Equal(captured, L"\x4E2D\x6587\x4E2D\x6587\x4E2D") &&
           output.Mode->CursorColumn == 79 && output.Mode->CursorRow == 1 && allocations == frees);
    cursorError = cursorUnmoved = FALSE;
    columns = 8;
    rows = 3;

    ResetCapture();
    output.Mode->CursorColumn = 7;
    output.Mode->CursorRow = 0;
    output.OutputString(&output, L"\x4E2D");
    assert(Equal(captured, L"\r\n\x4E2D") && output.Mode->CursorColumn == 2 && output.Mode->CursorRow == 1);

    ResetCapture();
    output.Mode->CursorColumn = 6;
    output.Mode->CursorRow = 0;
    output.OutputString(&output, L"\x4E2D");
    assert(Equal(captured, L"\x4E2D\r\n") && output.Mode->CursorColumn == 0 && output.Mode->CursorRow == 1);

    ResetCapture();
    output.Mode->CursorColumn = 7;
    output.Mode->CursorRow = 2;
    output.OutputString(&output, L"\x4E2D");
    assert(Equal(captured, L"\r\n\x4E2D") && output.Mode->CursorColumn == 2 &&
           output.Mode->CursorRow == 2 && scrollObserved);

    ResetCapture();
    output.Mode->CursorColumn = 0;
    output.Mode->CursorRow = 0;
    output.OutputString(&output, L"\x4E2D\r\n\x6587");
    assert(Equal(captured, L"\x4E2D\r\n\x6587") && output.Mode->CursorColumn == 2 && output.Mode->CursorRow == 1);

    ResetCapture();
    columns = 16;
    output.Mode->CursorColumn = 0;
    output.OutputString(&output, L"\x1B[1;30;m\x4E2D");
    assert(Equal(captured, L"\x1B[1;30;m\x4E2D") && !markerObserved);
    columns = 8;

    UINTN calls = outputCalls;
    failAllocation = TRUE;
    assert(output.OutputString(&output, L"\xFFF1\x4E2D\xFFF0") == EFI_OUT_OF_RESOURCES);
    assert(outputCalls == calls);
    failAllocation = FALSE;
    reenter = TRUE;
    ResetCapture();
    UINTN previousAllocations = allocations;
    output.OutputString(&output, L"\xFFF1\x4E2D\xFFF0");
    assert(allocations == previousAllocations + 2 && outputCalls == calls + 2);
    assert(Equal(captured, L"\x4E2D ") && !markerObserved && !(output.Mode->Attribute & 0x80) && allocations == frees);
    ResetCapture();
    output.Mode->CursorColumn = 0;
    warnWide = TRUE;
    assert(output.OutputString(&output, L"\x4E2D" L"A") == EFI_WARN_UNKNOWN_GLYPH);
    assert(Equal(captured, L"\x4E2D" L"A"));
    warnWide = FALSE;
    outputStatus = EFI_WARN_UNKNOWN_GLYPH;
    assert(output.OutputString(&output, L"A") == EFI_WARN_UNKNOWN_GLYPH);
    assert(output.OutputString(&output, 0) == EFI_INVALID_PARAMETER);
    RuntimeConsoleStop();
    assert(output.OutputString == Output);
    RuntimeConsoleStop();
    puts("RUNTIME CONSOLE ALL PASS");
    return 0;
}
