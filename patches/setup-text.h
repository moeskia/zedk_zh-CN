#ifndef ZEDK_SETUP_TEXT_H_
#define ZEDK_SETUP_TEXT_H_

STATIC inline UINTN
ZedkCharColumns (IN CHAR16 Ch, IN UINTN Mode)
{
  if ((Ch >= 0x1100) &&
      ((Ch <= 0x115f) || (Ch == 0x2329) || (Ch == 0x232a) ||
       ((Ch >= 0x2e80) && (Ch <= 0xa4cf) && (Ch != 0x303f)) ||
       ((Ch >= 0xac00) && (Ch <= 0xd7a3)) ||
       ((Ch >= 0xf900) && (Ch <= 0xfaff)) ||
       ((Ch >= 0xfe10) && (Ch <= 0xfe19)) ||
       ((Ch >= 0xfe30) && (Ch <= 0xfe6f)) ||
       ((Ch >= 0xff01) && (Ch <= 0xff60)) ||
       ((Ch >= 0xffe0) && (Ch <= 0xffe6)))) {
    return 2;
  }
  return Mode;
}

STATIC inline UINTN
ZedkTextColumns (IN CONST CHAR16 *String, IN UINTN Limit)
{
  UINTN Index;
  UINTN Columns;
  UINTN Mode;

  Columns = 0;
  Mode = 1;
  for (Index = 0; (Index < Limit) && (String[Index] != 0); Index++) {
    if (String[Index] == 0xfff0) {
      Mode = 1;
    } else if (String[Index] == 0xfff1) {
      Mode = 2;
    } else {
      Columns += ZedkCharColumns (String[Index], Mode);
    }
  }
  return Columns;
}

STATIC inline UINTN
ZedkTextPrefix (IN CONST CHAR16 *String, IN UINTN Columns)
{
  UINTN Index;
  UINTN Used;
  UINTN Mode;
  UINTN Width;

  Used = 0;
  Mode = 1;
  for (Index = 0; String[Index] != 0; Index++) {
    if (String[Index] == 0xfff0) {
      Mode = 1;
    } else if (String[Index] == 0xfff1) {
      Mode = 2;
    } else {
      Width = ZedkCharColumns (String[Index], Mode);
      if (Width > Columns - Used) {
        break;
      }
      Used += Width;
    }
  }
  return Index;
}

#endif
