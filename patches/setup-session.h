#ifndef ZEDK_UI_SESSION_H_
#define ZEDK_UI_SESSION_H_

#include <Protocol/ZedkSession.h>
#include <Library/UefiBootServicesTableLib.h>

STATIC inline ZEDK_SESSION_PROTOCOL *
ZedkUiSession (VOID)
{
  ZEDK_SESSION_PROTOCOL *Session;
  EFI_STATUS Status;

  Status = gBS->LocateProtocol (&gZedkSessionProtocolGuid, NULL, (VOID **)&Session);
  if (EFI_ERROR (Status) || (Session == NULL) ||
      (Session->Revision != ZEDK_SESSION_REVISION) || !Session->Active) {
    return NULL;
  }
  return Session;
}

#endif
