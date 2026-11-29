#include <Uefi.h>
#include <Library/BaseMemoryLib.h>
#include <string.h>

BOOLEAN EFIAPI CompareGuid (CONST GUID *First, CONST GUID *Second)
{
  return memcmp (First, Second, sizeof (*First)) == 0;
}
