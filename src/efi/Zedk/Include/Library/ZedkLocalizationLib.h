#ifndef ZEDK_LOCALIZATION_LIB_H_
#define ZEDK_LOCALIZATION_LIB_H_

#include <Uefi.h>
#include <Protocol/SimpleTextOut.h>

EFI_STATUS RuntimeHiiStart (EFI_BOOT_SERVICES *BootServices);
EFI_STATUS RuntimeHiiStop (VOID);
EFI_STATUS RuntimeConsoleStart (EFI_BOOT_SERVICES *BootServices, EFI_SIMPLE_TEXT_OUTPUT_PROTOCOL *Output);
VOID RuntimeConsoleStop (VOID);
EFI_STATUS RuntimeFontStart (EFI_BOOT_SERVICES *BootServices, CONST UINT8 *Package, UINTN Length);
EFI_STATUS RuntimeFontStop (VOID);

extern CONST UINT8 g_simple_font_pkg[];
extern CONST UINT32 g_simple_font_pkg_len;

#endif
