#include <assert.h>
#include <stdint.h>
#include <stdarg.h>
#include <stddef.h>
#include <stdlib.h>
#include <string.h>

#define STATIC static
#define IN
#define OUT
#define CONST const
#define TRUE 1
#define FALSE 0
#define MAX_UINTN SIZE_MAX
#define NARROW_CHAR 0xfff0
#define WIDE_CHAR 0xfff1
#define CHAR_CARRIAGE_RETURN 13
#define CHAR_LINEFEED 10
#define CHAR_NULL 0
#define CHAR_SPACE 32
#define ASSERT assert
#define CopyMem memcpy
#define AllocateZeroPool(Size) calloc(1, Size)
#define FreePool free
#define MIN(A, B) ((A) < (B) ? (A) : (B))
#define SPACE_BUFFER_SIZE 1000
typedef uint16_t CHAR16;
typedef uint16_t UINT16;
typedef size_t UINTN;
typedef int BOOLEAN;
typedef va_list VA_LIST;

#include "ZedkSetupText.h"

typedef struct { UINTN Attribute; } MODE;
typedef struct OUTPUT OUTPUT;
struct OUTPUT {
  MODE *Mode;
  void (*SetCursorPosition)(OUTPUT *, UINTN, UINTN);
  void (*SetAttribute)(OUTPUT *, UINTN);
  void (*OutputString)(OUTPUT *, CHAR16 *);
};
typedef OUTPUT EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL;
static CHAR16 Spaces[1001];
static CHAR16 *mSpaceBuffer = Spaces;
static UINTN Printed;
static void cursor(OUTPUT *out, UINTN col, UINTN row) { (void)out; (void)col; (void)row; }
static void attribute(OUTPUT *out, UINTN value) { out->Mode->Attribute = value; }
static void output(OUTPUT *out, CHAR16 *text) { (void)out; Printed += ZedkTextColumns(text, SIZE_MAX); }
static void UnicodeVSPrint(CHAR16 *dest, UINTN bytes, CHAR16 *format, VA_LIST args) {
  UINTN i = 0;
  (void)args;
  do { assert((i + 1) * sizeof(CHAR16) <= bytes); dest[i] = format[i]; } while (format[i++]);
}

/* SOURCE_WIDTH */
/* SOURCE_WRAP */
/* SOURCE_PRINT */

static UINTN print(OUTPUT *out, UINTN width, CHAR16 *text, ...) {
  VA_LIST args;
  UINTN result;
  va_start(args, text);
  result = PrintInternal(width, SIZE_MAX, SIZE_MAX, out, text, args);
  va_end(args);
  return result;
}

int main(void) {
  CHAR16 mixed[] = {0x4e2d, 0x6587, 'A', 0};
  CHAR16 legacy[] = {WIDE_CHAR, 'X', NARROW_CHAR, 'Y', 0};
  CHAR16 mixed_legacy[] = {WIDE_CHAR, 0x4e2d, 0x6587, NARROW_CHAR, 'A', 0};
  CHAR16 *line = NULL;
  UINTN index;
  UINT16 mode;
  MODE state = {7};
  OUTPUT console = {&state, cursor, attribute, output};
  for (UINTN i = 0; i < SPACE_BUFFER_SIZE; i++) { Spaces[i] = ' '; }
  assert(ZedkTextColumns(mixed, SIZE_MAX) == 5);
  assert(ZedkTextColumns(mixed, 1) == 2);
  assert(ZedkTextPrefix(mixed, 3) == 1);
  assert(ZedkTextPrefix(mixed, 4) == 2);
  assert(ZedkTextColumns(legacy, SIZE_MAX) == 3);
  assert(ZedkTextColumns(mixed_legacy, SIZE_MAX) == 5);
  assert(GetStringWidth(mixed) == 12);
  assert(GetStringWidth(legacy) == 8);
  assert(GetStringWidth(mixed_legacy) == 12);
  index = 0; mode = 1;
  assert(GetLineByWidth(mixed, 4, &mode, &index, &line) == 4);
  assert(index == 2 && line[0] == NARROW_CHAR && line[1] == 0x4e2d && line[2] == 0x6587 && line[3] == 0);
  free(line);
  assert(GetLineByWidth(mixed, 4, &mode, &index, &line) == 3 && index == 3 && line[1] == 'A');
  free(line);
  assert(GetLineByWidth(mixed, 4, &mode, &index, &line) == 0);
  index = 0; mode = 1;
  assert(GetLineByWidth(mixed, 1, &mode, &index, &line) == 0 && index == 0);
  assert(print(&console, 8, mixed) == 5 && Printed == 8);
  Printed = 0;
  assert(print(&console, 2, legacy) == 3 && Printed == 3);
  return 0;
}
