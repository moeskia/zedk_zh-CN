#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#undef NULL
#include <Uefi.h>
#include <Library/BaseLib.h>
#include <Library/BaseMemoryLib.h>
#include <Library/MemoryAllocationLib.h>

static BOOLEAN failAllocation;
static UINTN allocationCalls, freeCalls, allocationSize;
static VOID *original;

UINTN EFIAPI StrSize (CONST CHAR16 *text)
{
  CONST CHAR16 *end = text;
  while (*end != 0) { end++; }
  return (UINTN)(end - text + 1) * sizeof (*text);
}

VOID *EFIAPI AllocateCopyPool (UINTN size, CONST VOID *source)
{
  VOID *result;
  allocationCalls++;
  allocationSize = size;
  if (failAllocation) { return NULL; }
  result = malloc (size);
  assert (result != NULL);
  return memcpy (result, source, size);
}

VOID EFIAPI FreePool (VOID *buffer)
{
  assert (buffer == original);
  freeCalls++;
  free (buffer);
}

INTN EFIAPI StrCmp (CONST CHAR16 *first, CONST CHAR16 *second)
{
  while ((*first != 0) && (*first == *second)) { first++; second++; }
  return (INTN)*first - (INTN)*second;
}

INTN EFIAPI StriCmp (CONST CHAR16 *first, CONST CHAR16 *second)
{
  UINT16 left, right;
  while ((*first != 0) && (*second != 0)) {
    left = *first; right = *second;
    if ((left >= L'A') && (left <= L'Z')) { left = (UINT16)(left + (L'a' - L'A')); }
    if ((right >= L'A') && (right <= L'Z')) { right = (UINT16)(right + (L'a' - L'A')); }
    if (left != right) { return (INTN)left - (INTN)right; }
    first++; second++;
  }
  return (INTN)*first - (INTN)*second;
}

#include "../patches/setup-help.h"

static CHAR16 *Original (VOID)
{
  static CONST CHAR16 text[] = { L'o', L'l', L'd', 0 };
  allocationCalls = freeCalls = allocationSize = 0;
  failAllocation = FALSE;
  original = malloc (sizeof (text));
  assert (original != NULL);
  memcpy (original, text, sizeof (text));
  return original;
}

static CHAR16 *OriginalText (CONST CHAR16 *source)
{
  UINTN size = StrSize (source);
  allocationCalls = freeCalls = allocationSize = 0;
  failAllocation = FALSE;
  original = malloc (size);
  assert (original != NULL);
  memcpy (original, source, size);
  return original;
}

static VOID ExpectFallback (CONST EFI_IFR_OP_HEADER *opcode, CONST CHAR16 *prompt,
                            BOOLEAN unavailable, CONST CHAR16 *source, CONST CHAR16 *expected)
{
  CHAR16 *text = OriginalText (source);
  CHAR16 *result = ZedkFallbackHelp (opcode, prompt, unavailable, text);
  assert (result != text && allocationCalls == 1 && freeCalls == 1);
  assert (StrCmp (result, expected) == 0);
  free (result);
}

static VOID ExpectHelpRetained (CONST EFI_IFR_OP_HEADER *opcode, CONST CHAR16 *prompt,
                               BOOLEAN unavailable, CONST CHAR16 *source)
{
  CHAR16 *text = OriginalText (source);
  assert (ZedkFallbackHelp (opcode, prompt, unavailable, text) == text);
  assert (allocationCalls == 0 && freeCalls == 0);
  assert (StrCmp (text, source) == 0);
  free (text);
}

static VOID ExpectUnchanged (CONST EFI_GUID *guid, CONST EFI_IFR_OP_HEADER *opcode)
{
  CHAR16 *text = Original ();
  assert (ZedkOptionHelp (guid, opcode, text) == text);
  assert (allocationCalls == 0 && freeCalls == 0);
  assert (text[0] == L'o' && text[3] == 0);
  free (text);
}

int main (void)
{
  CONST ZEDK_OPTION_HELP_ENTRY *entry = NULL;
  EFI_IFR_NUMERIC question;
  EFI_IFR_REF reference;
  EFI_IFR_ACTION action;
  EFI_GUID other;
  CHAR16 *text, *result;
  UINTN index;
  STATIC CONST CHAR16 blank[] = { L' ', L'\t', L'\r', L'\n', 0 };
  STATIC CONST CHAR16 repeated[] = { L'O', L'p', L't', L'i', L'o', L'n', 0 };
  STATIC CONST CHAR16 mixedNoHelpString[] = { L'n', L'O', L' ', L'h', L'E', L'l', L'P', L' ', L's', L'T', L'r', L'i', L'n', L'G', 0 };
  STATIC CONST CHAR16 pathHelp[] = { L'C', L'u', L'r', L'r', L'e', L'n', L't', L' ', L'd', L'e', L'v', L'i', L'c', L'e', L' ', L'p', L'a', L't', L'h', L':', L' ', L'P', L'c', L'i', L'R', L'o', L'o', L't', L'(', L'0', L'x', L'0', L')', 0 };
  STATIC CONST CHAR16 chineseNoHelpText[] = { 0x65e0, 0x5e2e, 0x52a9, 0x6587, 0x672c, 0 };
  STATIC CONST CHAR16 chineseNoHelpDescription[] = { 0x65e0, 0x5e2e, 0x52a9, 0x8bf4, 0x660e, 0 };

  assert (sizeof (EFI_IFR_OP_HEADER) == 2);
  for (index = 0; index < ZEDK_OPTION_HELP_COUNT; index++) {
    if (gZedkOptionHelp[index].PromptId != 0) {
      entry = &gZedkOptionHelp[index];
      break;
    }
  }
  assert (entry != NULL);
  memset (&question, 0, sizeof (question));
  question.Header.OpCode = EFI_IFR_NUMERIC_OP;
  question.Header.Length = sizeof (question);
  question.Question.Header.Prompt = entry->PromptId;
  question.Question.Header.Help = 0x7abd;
  question.Question.QuestionId = entry->QuestionId;

  text = Original ();
  result = ZedkOptionHelp (&entry->FormSetGuid, &question.Header, text);
  assert (result != text && allocationCalls == 1 && freeCalls == 1);
  assert (allocationSize == StrSize (entry->Text));
  assert (memcmp (result, entry->Text, allocationSize) == 0);
  free (result);

  other = entry->FormSetGuid;
  other.Data1 ^= 1;
  ExpectUnchanged (&other, &question.Header);
  question.Question.QuestionId = 0;
  ExpectUnchanged (&entry->FormSetGuid, &question.Header);
  question.Question.QuestionId = entry->QuestionId;
  question.Question.Header.Prompt ^= 1;
  ExpectUnchanged (&entry->FormSetGuid, &question.Header);
  question.Question.Header.Prompt = entry->PromptId;
  question.Header.OpCode = EFI_IFR_SUBTITLE_OP;
  ExpectUnchanged (&entry->FormSetGuid, &question.Header);
  question.Header.OpCode = EFI_IFR_RESET_BUTTON_OP;
  ExpectUnchanged (&entry->FormSetGuid, &question.Header);
  question.Header.OpCode = EFI_IFR_NUMERIC_OP;
  question.Header.Length = sizeof (EFI_IFR_OP_HEADER) + sizeof (EFI_IFR_QUESTION_HEADER) - 1;
  ExpectUnchanged (&entry->FormSetGuid, &question.Header);
  question.Header.Length = sizeof (question);
  ExpectUnchanged (NULL, &question.Header);
  ExpectUnchanged (&entry->FormSetGuid, NULL);
  assert (ZedkOptionHelp (&entry->FormSetGuid, &question.Header, NULL) == NULL);

  text = Original ();
  failAllocation = TRUE;
  assert (ZedkOptionHelp (&entry->FormSetGuid, &question.Header, text) == text);
  assert (allocationCalls == 1 && freeCalls == 0);
  assert (text[0] == L'o' && text[3] == 0);
  free (text);

  memset (&question, 0, sizeof (question));
  question.Header.OpCode = EFI_IFR_NUMERIC_OP;
  question.Header.Length = sizeof (question);
  ExpectFallback (&question.Header, L"Value", FALSE, blank, gZedkMissingValueHelp);
  ExpectFallback (&question.Header, repeated, FALSE, repeated, gZedkMissingValueHelp);
  ExpectFallback (&question.Header, L"Value", FALSE, L"No help string", gZedkMissingValueHelp);
  ExpectFallback (&question.Header, L"Value", FALSE, mixedNoHelpString, gZedkMissingValueHelp);
  ExpectFallback (&question.Header, L"Value", FALSE, mixedNoHelpString, gZedkMissingValueHelp);
  ExpectFallback (&question.Header, L"Value", FALSE, chineseNoHelpText, gZedkMissingValueHelp);
  ExpectFallback (&question.Header, L"Value", FALSE, chineseNoHelpDescription, gZedkMissingValueHelp);
  ExpectHelpRetained (&question.Header, L"Value", FALSE, pathHelp);
  ExpectHelpRetained (&question.Header, L"Value", FALSE, L"Range: 0-255; changes apply after reboot.");

  question.Question.Flags = EFI_IFR_FLAG_READ_ONLY;
  ExpectFallback (&question.Header, L"Link state", FALSE, blank, gZedkMissingReadOnlyHelp);
  ExpectFallback (&question.Header, L"Link state", FALSE, L"No help string", gZedkMissingReadOnlyHelp);
  ExpectHelpRetained (&question.Header, L"Link state", FALSE, pathHelp);
  question.Question.Flags = 0;
  ExpectFallback (&question.Header, L"Current value", TRUE, blank, gZedkMissingUnavailableHelp);
  ExpectFallback (&question.Header, L"Current value", TRUE, L"No help string", gZedkMissingUnavailableHelp);

  memset (&reference, 0, sizeof (reference));
  reference.Header.OpCode = EFI_IFR_REF_OP;
  reference.Header.Length = sizeof (reference);
  ExpectFallback (&reference.Header, L"Open details", FALSE, blank, gZedkMissingReferenceHelp);
  ExpectFallback (&reference.Header, L"Open details", FALSE, L"No help string", gZedkMissingReferenceHelp);
  ExpectHelpRetained (&reference.Header, L"Open details", FALSE, pathHelp);

  memset (&action, 0, sizeof (action));
  action.Header.OpCode = EFI_IFR_ACTION_OP;
  action.Header.Length = sizeof (action);
  ExpectFallback (&action.Header, L"Apply changes", FALSE, blank, gZedkMissingActionHelp);
  ExpectFallback (&action.Header, L"Apply changes", FALSE, L"No help string", gZedkMissingActionHelp);
  ExpectHelpRetained (&action.Header, L"Apply changes", FALSE, pathHelp);

  text = OriginalText (blank);
  failAllocation = TRUE;
  assert (ZedkFallbackHelp (&action.Header, L"Apply changes", FALSE, text) == text);
  assert (allocationCalls == 1 && freeCalls == 0);
  assert (StrCmp (text, blank) == 0);
  free (text);

  puts ("ALL PASS: setup help IFR context, safe fallback, detail preservation and ownership");
  return 0;
}
