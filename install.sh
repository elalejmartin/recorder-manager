#!/bin/bash

# Script de instalación para Recorder Manager

set -e

echo "=== Instalando Recorder Manager ==="

# Detectar sistema operativo
OS="$(uname -s)"

# Instalar dependencias del sistema
if [ "$OS" = "Linux" ]; then
    echo "Detectado Linux..."

    # Verificar si es Ubuntu/Debian
    if command -v apt-get &> /dev/null; then
        echo "Instalando dependencias con apt..."
        sudo apt-get update
        sudo apt-get install -y ffmpeg python3-pip python3-venv pulseaudio-utils
    # Verificar si es Fedora
    elif command -v dnf &> /dev/null; then
        echo "Instalando dependencias con dnf..."
        sudo dnf install -y ffmpeg python3-pip pulseaudio-utils
    else
        echo "Por favor instala manualmente: ffmpeg, python3-pip, pulseaudio-utils"
    fi

elif [ "$OS" = "Darwin" ]; then
    echo "Detectado macOS..."

    # Verificar Homebrew
    if ! command -v brew &> /dev/null; then
        echo "Homebrew no encontrado. Instalando..."
        /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
    fi

    echo "Instalando dependencias con brew..."
    brew install ffmpeg python3
fi

# Crear entorno virtual
echo "Creando entorno virtual..."
python3 -m venv venv
source venv/bin/activate

# Instalar dependencias de Python
echo "Instalando dependencias de Python..."
pip install --upgrade pip
pip install -r requirements.txt

# Configurar inicio automático (solo Linux)
if [ "$OS" = "Linux" ]; then
    echo "Configurando inicio automático..."
    AUTOSTART_DIR="$HOME/.config/autostart"
    mkdir -p "$AUTOSTART_DIR"
    cp "$(dirname "$0")/recorder-manager.desktop" "$AUTOSTART_DIR/"
    echo "La aplicación se iniciará automáticamente al iniciar sesión."
fi

echo ""
echo "=== Instalación completada ==="
echo ""
echo "Para ejecutar la aplicación:"
echo "  source venv/bin/activate"
echo "  python recorder.py"
echo ""
echo "O usa el script run.sh"
