EFI_STATUS
ReadString (
  IN     UI_MENU_OPTION  *MenuOption,
  IN     CHAR16          *Prompt,
  IN OUT CHAR16          *StringPtr
  )
{
  EFI_STATUS     Status;
  EFI_INPUT_KEY  Key;
  CHAR16         NullCharacter;
  CHAR16         Space[2];
  CHAR16         *View;
  UINTN          Minimum;
  UINTN          Maximum;
  UINTN          Length;
  UINTN          Cursor;
  UINTN          First;
  UINTN          Count;
  UINTN          Columns;
  UINTN          CursorColumn;
  UINTN          ScreenSize;
  UINTN          Start;
  UINTN          Top;
  UINTN          DimensionsWidth;
  UINTN          DimensionsHeight;
  BOOLEAN        IsPassword;
  BOOLEAN        CursorVisible;

  DimensionsWidth = gStatementDimensions.RightColumn - gStatementDimensions.LeftColumn;
  DimensionsHeight = gStatementDimensions.BottomRow - gStatementDimensions.TopRow;
  if ((DimensionsWidth < 8) || (DimensionsHeight < 7)) {
    return EFI_UNSUPPORTED;
  }
  GetFieldFromOp (MenuOption->ThisTag->OpCode, &Minimum, &Maximum);
  IsPassword = (BOOLEAN)(MenuOption->ThisTag->OpCode->OpCode == EFI_IFR_PASSWORD_OP);
  ScreenSize = MAX (ZedkTextColumns (Prompt, MAX_UINTN) + 1, Maximum + 1);
  ScreenSize = MIN (ScreenSize, DimensionsWidth - 2);
  Columns = ScreenSize - 1;
  View = AllocateZeroPool ((MAX (StrLen (StringPtr), MAX (Maximum, ScreenSize)) + 1) * sizeof (CHAR16));
  if (View == NULL) {
    return EFI_OUT_OF_RESOURCES;
  }
  Start = (DimensionsWidth - ScreenSize - 2) / 2 + gStatementDimensions.LeftColumn + 1;
  Top = ((DimensionsHeight - 6) / 2) + gStatementDimensions.TopRow - 1;
  NullCharacter = 0;
  Space[0] = L' ';
  Space[1] = 0;
  CreateMultiStringPopUp (ScreenSize, 4, &NullCharacter, Prompt, Space, &NullCharacter);
  CursorVisible = gST->ConOut->Mode->CursorVisible;
  gST->ConOut->EnableCursor (gST->ConOut, TRUE);
  Cursor = StrLen (StringPtr);
  First = 0;
  for (;;) {
    Length = StrLen (StringPtr);
    if (First > Cursor) {
      First = Cursor;
    }
    while ((First < Cursor) &&
           ((IsPassword ? Cursor - First : ZedkTextColumns (StringPtr + First, Cursor - First)) >= Columns)) {
      First++;
    }
    gST->ConOut->SetAttribute (gST->ConOut, EFI_TEXT_ATTR (EFI_BLACK, EFI_LIGHTGRAY));
    SetUnicodeMem (View, Columns, L' ');
    View[Columns] = 0;
    PrintStringAt (Start + 1, Top + 3, View);
    Count = IsPassword ? MIN (Length - First, Columns) : ZedkTextPrefix (StringPtr + First, Columns);
    if (IsPassword) {
      SetUnicodeMem (View, Count, L'*');
    } else {
      CopyMem (View, StringPtr + First, Count * sizeof (CHAR16));
    }
    View[Count] = 0;
    PrintStringAt (Start + 1, Top + 3, View);
    CursorColumn = IsPassword ? Cursor - First : ZedkTextColumns (StringPtr + First, Cursor - First);
    gST->ConOut->SetCursorPosition (gST->ConOut, Start + 1 + CursorColumn, Top + 3);
    Status = WaitForKeyStroke (&Key);
    if (EFI_ERROR (Status)) {
      break;
    }
    if ((Key.UnicodeChar == 0) && (Key.ScanCode == SCAN_ESC)) {
      Status = EFI_DEVICE_ERROR;
      break;
    }
    if (Key.UnicodeChar == CHAR_CARRIAGE_RETURN) {
      Status = (Length >= Minimum) ? EFI_SUCCESS : EFI_DEVICE_ERROR;
      if (EFI_ERROR (Status)) {
        do {
          CreateDialog (&Key, &NullCharacter, gMiniString, gPressEnter, &NullCharacter, NULL);
        } while (Key.UnicodeChar != CHAR_CARRIAGE_RETURN);
      }
      break;
    }
    if (Key.UnicodeChar == 0) {
      if ((Key.ScanCode == SCAN_LEFT) && (Cursor > 0)) {
        Cursor--;
      } else if ((Key.ScanCode == SCAN_RIGHT) && (Cursor < Length)) {
        Cursor++;
      } else if (Key.ScanCode == SCAN_HOME) {
        Cursor = 0;
      } else if (Key.ScanCode == SCAN_END) {
        Cursor = Length;
      } else if ((Key.ScanCode == SCAN_DELETE) && (Cursor < Length)) {
        CopyMem (StringPtr + Cursor, StringPtr + Cursor + 1, (Length - Cursor) * sizeof (CHAR16));
      }
    } else if (Key.UnicodeChar == CHAR_BACKSPACE) {
      if (Cursor > 0) {
        CopyMem (StringPtr + Cursor - 1, StringPtr + Cursor, (Length - Cursor + 1) * sizeof (CHAR16));
        Cursor--;
      }
    } else if ((Length < Maximum) && (Key.UnicodeChar >= L' ') &&
               (Key.UnicodeChar != 0xfff0) && (Key.UnicodeChar != 0xfff1)) {
      CopyMem (StringPtr + Cursor + 1, StringPtr + Cursor, (Length - Cursor + 1) * sizeof (CHAR16));
      StringPtr[Cursor++] = Key.UnicodeChar;
    }
  }
  gST->ConOut->SetAttribute (gST->ConOut, EFI_TEXT_ATTR (EFI_LIGHTGRAY, EFI_BLACK));
  gST->ConOut->EnableCursor (gST->ConOut, CursorVisible);
  FreePool (View);
  return Status;
}
