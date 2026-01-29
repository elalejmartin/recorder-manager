#!/bin/bash

# Script para configurar el inicio automático de Recorder Manager

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DESKTOP_FILE="$SCRIPT_DIR/recorder-manager.desktop"
AUTOSTART_DIR="$HOME/.config/autostart"

# Actualizar la ruta en el archivo .desktop (escapando espacios para .desktop)
ESCAPED_DIR="${SCRIPT_DIR// /\\ }"
sed -i "s|Exec=.*|Exec=$ESCAPED_DIR/run.sh|g" "$DESKTOP_FILE"

# Crear directorio de autostart si no existe
mkdir -p "$AUTOSTART_DIR"

# Copiar archivo .desktop
cp "$DESKTOP_FILE" "$AUTOSTART_DIR/"

echo "Recorder Manager se iniciará automáticamente al iniciar sesión."
echo ""
echo "Para desactivar el inicio automático, elimina:"
echo "  $AUTOSTART_DIR/recorder-manager.desktop"
