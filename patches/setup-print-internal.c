UINTN
PrintInternal (
  IN UINTN                            Width,
  IN UINTN                            Column,
  IN UINTN                            Row,
  IN EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL  *Out,
  IN CHAR16                           *Fmt,
  IN VA_LIST                          Args
  )
{
  CHAR16 *Buffer;
  UINTN PrintWidth;
  UINTN Padding;
  UINTN Chunk;

  Buffer = AllocateZeroPool (0x10000);
  if (Buffer == NULL) {
    return 0;
  }
  if (Column != (UINTN)-1) {
    Out->SetCursorPosition (Out, Column, Row);
  }
  UnicodeVSPrint (Buffer, 0x10000, Fmt, Args);
  Out->SetAttribute (Out, Out->Mode->Attribute & 0x7f);
  Out->OutputString (Out, Buffer);
  PrintWidth = ZedkTextColumns (Buffer, MAX_UINTN);
  Padding = (PrintWidth < Width) ? Width - PrintWidth : 0;
  while (Padding > 0) {
    Chunk = MIN (Padding, SPACE_BUFFER_SIZE);
    Out->OutputString (Out, &mSpaceBuffer[SPACE_BUFFER_SIZE - Chunk]);
    Padding -= Chunk;
  }
  FreePool (Buffer);
  return PrintWidth;
}
