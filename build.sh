#!/usr/bin/env bash
# Gera o Pulso-x86_64.AppImage
set -euo pipefail
cd "$(dirname "$0")"
rm -rf build && mkdir -p build/AppDir/pulso tools
D=build/AppDir/pulso
cp src/pulso.py "$D/"
cp src/AppRun src/pulso.svg src/pulso.desktop src/pulso-menu.png build/AppDir/
chmod +x build/AppDir/AppRun
for m in 64 32; do
    x=""; [ "$m" = 32 ] && x=32
    g++ -m$m -std=c++17 -O2 -fPIC -shared -static-libstdc++ -static-libgcc src/pulso_layer.cpp -o "$D/libpulso$x.so"
    gcc -m$m -O2 -fPIC -shared src/pulso_gl.c -o "$D/libpulso_gl$x.so" -ldl
done
[ -f tools/appimagetool ] || curl -sSfL -o tools/appimagetool https://github.com/AppImage/appimagetool/releases/download/1.9.0/appimagetool-x86_64.AppImage
[ -f tools/runtime ] || curl -sSfL -o tools/runtime https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64
chmod +x tools/appimagetool
ARCH=x86_64 tools/appimagetool --appimage-extract-and-run --runtime-file tools/runtime build/AppDir Pulso-x86_64.AppImage
