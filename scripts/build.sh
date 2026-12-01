#!/bin/bash
# Copyright 2026 Christian Kohlschuetter
set -euo pipefail
cd "$(dirname "$0")/.."
baseDir=$(pwd)
profile=$1
shift
case $profile in
  main) edkDir=$baseDir/dependencies/edk2 ;;
  display) edkDir=$baseDir/worktrees/edk2-stable202508 ;;
  *) echo 'Usage: build.sh main|display [module ...]' >&2; exit 1 ;;
esac
targetDir=$baseDir/target/build/$profile
mkdir -p "$targetDir"
targets=("$@")
set --
export SOURCE_DATE_EPOCH=$(git -C "$baseDir" log -1 --format=%ct)
cd "$edkDir"
unset WORKSPACE EDK_TOOLS_PATH CONF_PATH
set +u
. ./edksetup.sh
set -u
packagePath=$(python3 -c 'import os; print(os.pathsep)')
if [[ $packagePath == \; ]]; then
  export WORKSPACE="$(cygpath -m "$edkDir")"
  export EDK_TOOLS_PATH="$(cygpath -m "$edkDir/BaseTools")"
  export CONF_PATH="$(cygpath -m "$edkDir/Conf")"
  packagePath="$(cygpath -m "$edkDir");$(cygpath -m "$baseDir/src/efi")"
else
  packagePath="$edkDir:$baseDir/src/efi"
fi
export PACKAGES_PATH=$packagePath
if [[ $(uname -m) != x86_64 ]]; then
  export GCC5_BIN=x86_64-elf-
fi
if [[ ${#targets[@]} == 0 ]]; then
  targets=(MdeModulePkg/Bus/Pci/PciSioSerialDxe MdeModulePkg/Universal/Console/TerminalDxe MdeModulePkg/Universal/SetupBrowserDxe MdeModulePkg/Application/UiApp ShellPkg/Application/Shell Edk2PlatformDrivers/FtdiUsbSerialDxe)
fi
for target in "${targets[@]}"; do
  package=${target%%/*}
  name=${target##*/}
  inf=$target/$name.inf
  if [[ -f $baseDir/src/efi/$inf ]]; then
    infPath=$baseDir/src/efi/$inf
  else
    infPath=$edkDir/$inf
  fi
  baseName=$(sed -n 's/^[[:space:]]*BASE_NAME[[:space:]]*=[[:space:]]*//p' "$infPath" | head -n1 | tr -d '\r')
  build -p "$package/$package.dsc" -m "$inf" -a X64 -t GCC5 -b RELEASE -n 2
  buildName=${package%Pkg}
  artifact=$baseName
  [[ $baseName != Shell ]] || artifact=Shell_EA4BB293-2D7F-4456-A681-1F22F42CD0BC
  cp "Build/$buildName/RELEASE_GCC5/X64/$artifact.efi" "$targetDir/$baseName.efi"
done
