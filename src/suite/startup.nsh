echo -off
for %a in fs0 fs1 fs2 fs3 fs4 fs5
  if exist %a:\ZedkLauncher.efi then
    %a:
    cd \
    ZedkLauncher.efi
    exit
  endif
endfor
