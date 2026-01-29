#!/bin/bash

# Script para ejecutar Recorder Manager

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Ejecutar la aplicación con Python del sistema
python3 "$SCRIPT_DIR/recorder.py" &

echo "Recorder Manager iniciado"
