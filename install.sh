#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -P "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
chmod +x "${ROOT}/bin/printgod"

mkdir -p "${HOME}/.local/bin" "${HOME}/.config/omarchy/plugins" "${HOME}/.local/share/applications"

ln -sfn "${ROOT}/bin/printgod" "${HOME}/.local/bin/printgod"
rm -rf "${HOME}/.config/omarchy/plugins/dorlerolyat.printgod"
cp -r "${ROOT}/plugin" "${HOME}/.config/omarchy/plugins/dorlerolyat.printgod"

cat > "${HOME}/.local/share/applications/printgod.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=PrintGod
Comment=Capture, style, and print anything
Exec=${HOME}/.local/bin/printgod %U
Icon=printer
Terminal=false
Categories=Utility;Office;Printing;
StartupWMClass=printgod
EOF

echo "Installed PrintGod:"
echo "  CLI:     ${HOME}/.local/bin/printgod -> ${ROOT}/bin/printgod"
echo "  Plugin:  ${HOME}/.config/omarchy/plugins/dorlerolyat.printgod (copied from ${ROOT}/plugin)"
echo "  Desktop: ${HOME}/.local/share/applications/printgod.desktop"
