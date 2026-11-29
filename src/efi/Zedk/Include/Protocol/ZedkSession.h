#ifndef ZEDK_SESSION_PROTOCOL_H_
#define ZEDK_SESSION_PROTOCOL_H_

#include <Uefi.h>

#define ZEDK_SESSION_PROTOCOL_GUID \
  { 0x7b578388, 0xa58f, 0x4f96, { 0xb9, 0x0d, 0xa3, 0x7f, 0xf2, 0xa4, 0xc7, 0x11 } }
#define ZEDK_SESSION_REVISION 1

typedef enum {
  ZedkSessionSetup = 0,
  ZedkSessionShell = 1,
  ZedkSessionContinue = 2
} ZEDK_SESSION_ACTION;

typedef struct {
  UINT64   Revision;
  UINT32   Action;
  BOOLEAN  Active;
} ZEDK_SESSION_PROTOCOL;

extern EFI_GUID gZedkSessionProtocolGuid;

#endif
