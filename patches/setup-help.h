#ifndef ZEDK_SETUP_HELP_H
#define ZEDK_SETUP_HELP_H

#include <Uefi/UefiInternalFormRepresentation.h>
#include "ZedkSetupHelpData.h"

STATIC BOOLEAN
ZedkQuestionOpcode (
  IN UINT8 OpCode
  )
{
  switch (OpCode) {
    case EFI_IFR_ONE_OF_OP:
    case EFI_IFR_CHECKBOX_OP:
    case EFI_IFR_NUMERIC_OP:
    case EFI_IFR_PASSWORD_OP:
    case EFI_IFR_ACTION_OP:
    case EFI_IFR_REF_OP:
    case EFI_IFR_DATE_OP:
    case EFI_IFR_TIME_OP:
    case EFI_IFR_STRING_OP:
    case EFI_IFR_ORDERED_LIST_OP:
      return TRUE;
    default:
      return FALSE;
  }
}

STATIC CHAR16
ZedkFoldAscii (
  IN CHAR16 Character
  )
{
  return (Character >= L'A') && (Character <= L'Z') ?
         (CHAR16)(Character + (L'a' - L'A')) : Character;
}

STATIC BOOLEAN
ZedkNoHelpText (
  IN CONST CHAR16 *Text
  )
{
  STATIC CONST CHAR16 *Placeholders[] = {
    L"No help string",
    L"无帮助文本",
    L"无帮助说明"
  };
  UINTN Index;
  UINTN Character;

  for (Index = 0; Index < ARRAY_SIZE (Placeholders); Index++) {
    for (Character = 0;
         (Text[Character] != L'\0') &&
         (ZedkFoldAscii (Text[Character]) == ZedkFoldAscii (Placeholders[Index][Character]));
         Character++)
    {
    }
    if ((Text[Character] == L'\0') && (Placeholders[Index][Character] == L'\0')) {
      return TRUE;
    }
  }
  return FALSE;
}

STATIC CHAR16 *
ZedkOptionHelp (
  IN CONST EFI_GUID         *FormSetGuid,
  IN CONST EFI_IFR_OP_HEADER *OpCode,
  IN CHAR16                  *Original
  )
{
  EFI_QUESTION_ID QuestionId;
  EFI_STRING_ID   PromptId;
  UINTN           Index;
  CHAR16          *Replacement;

  if ((FormSetGuid == NULL) || (OpCode == NULL) || (Original == NULL) ||
      !ZedkQuestionOpcode (OpCode->OpCode) ||
      (OpCode->Length < sizeof (*OpCode) + sizeof (EFI_IFR_QUESTION_HEADER)))
  {
    return Original;
  }

  QuestionId = ((CONST EFI_IFR_QUESTION_HEADER *)((CONST UINT8 *)OpCode + sizeof (*OpCode)))->QuestionId;
  PromptId = ((CONST EFI_IFR_QUESTION_HEADER *)((CONST UINT8 *)OpCode + sizeof (*OpCode)))->Header.Prompt;
  for (Index = 0; Index < ZEDK_OPTION_HELP_COUNT; Index++) {
    if ((QuestionId == gZedkOptionHelp[Index].QuestionId) &&
        ((gZedkOptionHelp[Index].PromptId == 0) || (PromptId == gZedkOptionHelp[Index].PromptId)) &&
        CompareGuid (FormSetGuid, &gZedkOptionHelp[Index].FormSetGuid))
    {
      Replacement = AllocateCopyPool (StrSize (gZedkOptionHelp[Index].Text), gZedkOptionHelp[Index].Text);
      if (Replacement != NULL) {
        FreePool (Original);
        return Replacement;
      }
      return Original;
    }
  }

  return Original;
}

STATIC CHAR16 *
ZedkFallbackHelp (
  IN CONST EFI_IFR_OP_HEADER *OpCode,
  IN CONST CHAR16           *Prompt,
  IN BOOLEAN                 Unavailable,
  IN CHAR16                 *Original
  )
{
  CONST EFI_IFR_QUESTION_HEADER *Question;
  CONST CHAR16                 *Text;
  CONST CHAR16                 *Cursor;
  CHAR16                       *Replacement;

  if ((OpCode == NULL) || (Original == NULL) ||
      !ZedkQuestionOpcode (OpCode->OpCode) ||
      (OpCode->Length < sizeof (*OpCode) + sizeof (*Question)))
  {
    return Original;
  }

  for (Cursor = Original; (*Cursor == L' ') || (*Cursor == L'\r') ||
       (*Cursor == L'\n') || (*Cursor == L'\t'); Cursor++) {}
  if ((*Cursor != 0) && ((Prompt == NULL) || (StrCmp (Original, Prompt) != 0)) &&
      !ZedkNoHelpText (Original))
  {
    return Original;
  }

  Question = (CONST EFI_IFR_QUESTION_HEADER *)((CONST UINT8 *)OpCode + sizeof (*OpCode));
  if (Unavailable) {
    Text = gZedkMissingUnavailableHelp;
  } else if ((Question->Flags & EFI_IFR_FLAG_READ_ONLY) != 0) {
    Text = gZedkMissingReadOnlyHelp;
  } else if (OpCode->OpCode == EFI_IFR_REF_OP) {
    Text = gZedkMissingReferenceHelp;
  } else if (OpCode->OpCode == EFI_IFR_ACTION_OP) {
    Text = gZedkMissingActionHelp;
  } else {
    Text = gZedkMissingValueHelp;
  }
  Replacement = AllocateCopyPool (StrSize (Text), Text);
  if (Replacement != NULL) {
    FreePool (Original);
    return Replacement;
  }
  return Original;
}

#endif
