#!/bin/sh
# Sets MWB up on Linux (an X11 session, such as XFCE). It downloads nothing: it checks for the system's own tools
# and Python packages, says which are missing (and the apt command that would add them), and creates .venv from the
# system Python, so MWB uses Debian's signed packages (PIL, GTK through PyGObject) instead of PyPI wheels.
#
#   tools/setup_linux.sh               check, and create .venv
#   tools/setup_linux.sh --autostart   also start MWB when you log in (~/.config/autostart/mwb.desktop)
cd "$(dirname "$0")/.." || exit 1
ROOT=$(pwd)
missing=""

need_cmd() {  # command, Debian package
  command -v "$1" >/dev/null 2>&1 || missing="$missing $2"
}
need_py() {   # python import, Debian package
  python3 -c "$1" >/dev/null 2>&1 || missing="$missing $2"
}

[ "$XDG_SESSION_TYPE" = "wayland" ] && echo "Note: this is a Wayland session. MWB needs X11 (log in to XFCE on X11)."
need_cmd python3 python3
need_cmd xdotool xdotool
need_cmd xclip xclip
need_cmd pw-record pipewire-bin
need_cmd pw-dump pipewire-bin
need_cmd notify-send libnotify-bin
need_cmd xdg-open xdg-utils
need_cmd gio libglib2.0-bin
need_py "import tkinter" python3-tk
need_py "import PIL" python3-pil
need_py "import gi; gi.require_version('Gtk', '3.0'); from gi.repository import Gtk" "python3-gi gir1.2-gtk-3.0"
need_py "import gi; gi.require_version('AyatanaAppIndicator3', '0.1')" gir1.2-ayatanaappindicator3-0.1
for lib in libX11.so.6 libXtst.so.6 libXfixes.so.3 libXext.so.6 libXss.so.1; do
  ldconfig -p | grep -q "$lib" || missing="$missing $lib"
done

if [ -n "$missing" ]; then
  echo "Missing:$missing"
  echo "They come from your distribution; on Debian or Kali: sudo apt install$missing"
else
  echo "All the system tools MWB needs are here."
fi

if [ ! -x .venv/bin/python ]; then
  python3 -m venv --system-site-packages --without-pip .venv && echo "Created .venv (system packages, no downloads)."
else
  echo ".venv is already there."
fi

if [ "$1" = "--autostart" ]; then
  mkdir -p "$HOME/.config/autostart"
  cat > "$HOME/.config/autostart/mwb.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=MWB
Comment=Dictation, meetings and the daily journal
Exec="$ROOT/start-mwb.sh"
X-GNOME-Autostart-enabled=true
EOF
  echo "MWB will start when you log in. To stop that, delete ~/.config/autostart/mwb.desktop."
fi
echo "Next: ./set-api-key.sh to add your Groq key, then ./start-mwb.sh"
