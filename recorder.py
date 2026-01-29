#!/usr/bin/env python3
"""
Screen Recorder Manager - Aplicación de grabación de pantalla y audio
Funciona en Linux (Ubuntu) y macOS
"""

import sys
import os
import subprocess
import json
import signal
from datetime import datetime
from pathlib import Path
import platform
import threading

import gi
gi.require_version('Gtk', '3.0')
gi.require_version('Gdk', '3.0')
gi.require_version('AyatanaAppIndicator3', '0.1')
from gi.repository import Gtk, Gdk, GLib, AyatanaAppIndicator3
import cairo

try:
    from screeninfo import get_monitors
except ImportError:
    get_monitors = None


class Config:
    """Maneja la configuración persistente de la aplicación"""

    def __init__(self):
        self.config_dir = Path.home() / ".config" / "recorder-manager"
        self.config_file = self.config_dir / "config.json"
        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.data = self.load()

    def load(self):
        if self.config_file.exists():
            try:
                with open(self.config_file, 'r') as f:
                    return json.load(f)
            except:
                pass
        return {
            "output_folder": str(Path.home() / "Videos" / "Recordings"),
            "record_mic": True,
            "record_system_audio": True,
            "selected_monitor": 0,
            "selected_mic": "",
            "video_quality": "medium",
            "fps": 30
        }

    def save(self):
        with open(self.config_file, 'w') as f:
            json.dump(self.data, f, indent=2)

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value
        self.save()


class RecordingBorder(Gtk.Window):
    """Ventana transparente con borde rojo para marcar la pantalla grabando"""

    def __init__(self, x, y, width, height):
        super().__init__(type=Gtk.WindowType.POPUP)

        self.set_app_paintable(True)
        self.set_decorated(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_accept_focus(False)

        # Hacer la ventana transparente
        screen = self.get_screen()
        visual = screen.get_rgba_visual()
        if visual:
            self.set_visual(visual)

        # Posición y tamaño
        self.border_width = 4
        self.move(x, y)
        self.set_default_size(width, height)

        # Permitir que los clicks pasen a través
        self.input_shape_combine_region(cairo.Region())

        self.connect("draw", self.on_draw)

    def on_draw(self, widget, cr):
        # Fondo transparente
        cr.set_source_rgba(0, 0, 0, 0)
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.paint()

        # Borde rojo
        cr.set_operator(cairo.OPERATOR_OVER)
        cr.set_source_rgba(1, 0, 0, 0.9)  # Rojo
        cr.set_line_width(self.border_width)

        width = self.get_allocated_width()
        height = self.get_allocated_height()

        # Dibujar rectángulo del borde
        offset = self.border_width / 2
        cr.rectangle(offset, offset, width - self.border_width, height - self.border_width)
        cr.stroke()

        return False


class ScreenRecorder:
    """Maneja la grabación de pantalla usando FFmpeg"""

    def __init__(self, config):
        self.config = config
        self.process = None
        self.is_recording = False
        self.current_file = None
        self.system = platform.system()
        self.border_window = None

    def get_monitors_list(self):
        """Obtiene información de monitores"""
        monitors = []
        if get_monitors:
            try:
                for i, m in enumerate(get_monitors()):
                    monitors.append({
                        "index": i,
                        "name": f"Monitor {i+1}: {m.width}x{m.height}",
                        "width": m.width,
                        "height": m.height,
                        "x": m.x,
                        "y": m.y
                    })
            except:
                pass
        if not monitors:
            monitors.append({
                "index": 0,
                "name": "Monitor principal",
                "width": 1920,
                "height": 1080,
                "x": 0,
                "y": 0
            })
        return monitors

    def get_microphones(self):
        """Obtiene lista de micrófonos disponibles"""
        mics = []
        try:
            # Obtener toda la info de sources
            result = subprocess.run(
                ["pactl", "list", "sources"],
                capture_output=True, text=True, timeout=5
            )
            if result.returncode == 0:
                current_name = None
                current_desc = None

                for line in result.stdout.split('\n'):
                    line = line.strip()

                    # Buscar nombre (Nombre: o Name:)
                    if line.startswith("Nombre:") or line.startswith("Name:"):
                        current_name = line.split(":", 1)[1].strip()

                    # Buscar descripción (Descripción: o Description:)
                    elif line.startswith("Descripción:") or line.startswith("Description:"):
                        current_desc = line.split(":", 1)[1].strip()

                        # Si tenemos nombre y descripción, y no es un monitor
                        if current_name and ".monitor" not in current_name:
                            mics.append({
                                "id": current_name,
                                "name": current_desc
                            })
                        current_name = None
                        current_desc = None
        except:
            pass

        if not mics:
            mics.append({"id": "default", "name": "Micrófono predeterminado"})
        return mics

    def get_quality_params(self):
        quality = self.config.get("video_quality", "medium")
        if quality == "low":
            return ["-crf", "32", "-preset", "ultrafast"]
        elif quality == "high":
            return ["-crf", "18", "-preset", "medium"]
        else:
            return ["-crf", "23", "-preset", "fast"]

    def get_audio_sources_linux(self):
        sources = []

        if self.config.get("record_system_audio", True):
            try:
                result = subprocess.run(
                    ["pactl", "get-default-sink"],
                    capture_output=True, text=True, timeout=5
                )
                if result.returncode == 0:
                    default_sink = result.stdout.strip()
                    sources.append(f"{default_sink}.monitor")
            except:
                sources.append("default")

        if self.config.get("record_mic", True):
            selected_mic = self.config.get("selected_mic", "")
            if selected_mic and selected_mic != "default":
                sources.append(selected_mic)
            else:
                try:
                    result = subprocess.run(
                        ["pactl", "get-default-source"],
                        capture_output=True, text=True, timeout=5
                    )
                    if result.returncode == 0:
                        default_source = result.stdout.strip()
                        if ".monitor" not in default_source:
                            sources.append(default_source)
                except:
                    pass

        return sources

    def build_ffmpeg_command(self, output_file):
        monitors = self.get_monitors_list()
        selected = self.config.get("selected_monitor", 0)

        if selected >= len(monitors):
            selected = 0

        monitor = monitors[selected]
        fps = self.config.get("fps", 30)
        quality_params = self.get_quality_params()

        cmd = ["ffmpeg", "-y"]

        # Video
        cmd.extend([
            "-f", "x11grab",
            "-framerate", str(fps),
            "-video_size", f"{monitor['width']}x{monitor['height']}",
            "-i", f":0.0+{monitor['x']},{monitor['y']}"
        ])

        # Audio
        audio_sources = self.get_audio_sources_linux()
        for source in audio_sources:
            cmd.extend(["-f", "pulse", "-i", source])

        # Encoding
        cmd.extend(["-c:v", "libx264"])
        cmd.extend(quality_params)
        cmd.extend(["-pix_fmt", "yuv420p"])

        if len(audio_sources) > 1:
            # Mezclar audio sin reducir volumen (normalize=0) y aplicar ganancia
            cmd.extend([
                "-filter_complex",
                "[1:a]volume=1.0[a1];[2:a]volume=1.0[a2];[a1][a2]amix=inputs=2:duration=first:normalize=0[aout]",
                "-map", "0:v", "-map", "[aout]",
                "-c:a", "aac", "-b:a", "192k"
            ])
        elif len(audio_sources) == 1:
            cmd.extend(["-c:a", "aac", "-b:a", "192k"])
        else:
            cmd.extend(["-an"])

        cmd.append(output_file)
        return cmd

    def show_border(self):
        """Muestra el borde rojo en el monitor seleccionado"""
        monitors = self.get_monitors_list()
        selected = self.config.get("selected_monitor", 0)
        if selected >= len(monitors):
            selected = 0
        monitor = monitors[selected]

        self.border_window = RecordingBorder(
            monitor['x'], monitor['y'],
            monitor['width'], monitor['height']
        )
        self.border_window.show_all()

    def hide_border(self):
        """Oculta el borde rojo"""
        if self.border_window:
            self.border_window.hide()
            self.border_window.destroy()
            self.border_window = None

    def start_recording(self):
        if self.is_recording:
            return False, "Ya hay una grabación en curso"

        try:
            subprocess.run(["ffmpeg", "-version"], capture_output=True, check=True)
        except:
            return False, "FFmpeg no está instalado"

        output_folder = Path(self.config.get("output_folder"))
        output_folder.mkdir(parents=True, exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        self.current_file = str(output_folder / f"grabacion_{timestamp}.mp4")

        cmd = self.build_ffmpeg_command(self.current_file)

        try:
            self.process = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE
            )
            self.is_recording = True

            # Mostrar borde rojo
            GLib.idle_add(self.show_border)

            return True, self.current_file
        except Exception as e:
            return False, str(e)

    def stop_recording(self):
        if not self.is_recording or not self.process:
            return False, "No hay grabación"

        # Ocultar borde rojo
        GLib.idle_add(self.hide_border)

        try:
            self.process.stdin.write(b'q')
            self.process.stdin.flush()
            self.process.wait(timeout=10)
        except:
            self.process.terminate()
            try:
                self.process.wait(timeout=5)
            except:
                self.process.kill()

        self.is_recording = False
        saved_file = self.current_file
        self.current_file = None
        self.process = None

        return True, saved_file


class SettingsDialog(Gtk.Dialog):
    """Diálogo de configuración"""

    def __init__(self, parent, config, recorder):
        super().__init__(title="Configuración", transient_for=parent, flags=0)
        self.config = config
        self.recorder = recorder
        self.set_default_size(500, 400)

        self.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_SAVE, Gtk.ResponseType.OK
        )

        box = self.get_content_area()
        box.set_spacing(10)
        box.set_margin_start(15)
        box.set_margin_end(15)
        box.set_margin_top(15)
        box.set_margin_bottom(15)

        # Carpeta de salida
        folder_frame = Gtk.Frame(label="Carpeta de Grabaciones")
        folder_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        folder_box.set_margin_start(10)
        folder_box.set_margin_end(10)
        folder_box.set_margin_top(10)
        folder_box.set_margin_bottom(10)

        self.folder_entry = Gtk.Entry()
        self.folder_entry.set_text(self.config.get("output_folder"))
        self.folder_entry.set_editable(False)
        self.folder_entry.set_hexpand(True)

        folder_btn = Gtk.Button(label="Seleccionar...")
        folder_btn.connect("clicked", self.on_select_folder)

        folder_box.pack_start(self.folder_entry, True, True, 0)
        folder_box.pack_start(folder_btn, False, False, 0)
        folder_frame.add(folder_box)
        box.pack_start(folder_frame, False, False, 0)

        # Monitor
        monitor_frame = Gtk.Frame(label="Monitor a Grabar")
        monitor_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        monitor_box.set_margin_start(10)
        monitor_box.set_margin_end(10)
        monitor_box.set_margin_top(10)
        monitor_box.set_margin_bottom(10)

        self.monitor_combo = Gtk.ComboBoxText()
        monitors = self.recorder.get_monitors_list()
        for m in monitors:
            self.monitor_combo.append(str(m["index"]), m["name"])
        self.monitor_combo.set_active_id(str(self.config.get("selected_monitor", 0)))

        monitor_box.pack_start(self.monitor_combo, False, False, 0)
        monitor_frame.add(monitor_box)
        box.pack_start(monitor_frame, False, False, 0)

        # Audio
        audio_frame = Gtk.Frame(label="Audio")
        audio_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        audio_box.set_margin_start(10)
        audio_box.set_margin_end(10)
        audio_box.set_margin_top(10)
        audio_box.set_margin_bottom(10)

        self.mic_check = Gtk.CheckButton(label="Grabar micrófono")
        self.mic_check.set_active(self.config.get("record_mic", True))
        self.mic_check.connect("toggled", self.on_mic_toggled)
        audio_box.pack_start(self.mic_check, False, False, 0)

        # Selector de micrófono
        mic_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        mic_box.set_margin_start(20)
        mic_label = Gtk.Label(label="Micrófono:")
        self.mic_combo = Gtk.ComboBoxText()
        mics = self.recorder.get_microphones()
        for mic in mics:
            self.mic_combo.append(mic["id"], mic["name"])
        saved_mic = self.config.get("selected_mic", "")
        if saved_mic:
            self.mic_combo.set_active_id(saved_mic)
        else:
            self.mic_combo.set_active(0)
        self.mic_combo.set_sensitive(self.mic_check.get_active())

        mic_box.pack_start(mic_label, False, False, 0)
        mic_box.pack_start(self.mic_combo, True, True, 0)
        audio_box.pack_start(mic_box, False, False, 0)

        self.system_audio_check = Gtk.CheckButton(label="Grabar audio del sistema")
        self.system_audio_check.set_active(self.config.get("record_system_audio", True))
        audio_box.pack_start(self.system_audio_check, False, False, 0)

        audio_frame.add(audio_box)
        box.pack_start(audio_frame, False, False, 0)

        # Calidad
        quality_frame = Gtk.Frame(label="Calidad de Video")
        quality_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        quality_box.set_margin_start(10)
        quality_box.set_margin_end(10)
        quality_box.set_margin_top(10)
        quality_box.set_margin_bottom(10)

        self.quality_combo = Gtk.ComboBoxText()
        self.quality_combo.append("low", "Baja (archivo pequeño)")
        self.quality_combo.append("medium", "Media (recomendado)")
        self.quality_combo.append("high", "Alta (archivo grande)")
        self.quality_combo.set_active_id(self.config.get("video_quality", "medium"))
        quality_box.pack_start(self.quality_combo, False, False, 0)

        fps_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        fps_label = Gtk.Label(label="FPS:")
        self.fps_combo = Gtk.ComboBoxText()
        for fps in ["15", "24", "30", "60"]:
            self.fps_combo.append(fps, fps)
        self.fps_combo.set_active_id(str(self.config.get("fps", 30)))
        fps_box.pack_start(fps_label, False, False, 0)
        fps_box.pack_start(self.fps_combo, False, False, 0)
        quality_box.pack_start(fps_box, False, False, 0)

        quality_frame.add(quality_box)
        box.pack_start(quality_frame, False, False, 0)

        self.show_all()

    def on_mic_toggled(self, button):
        self.mic_combo.set_sensitive(button.get_active())

    def on_select_folder(self, button):
        dialog = Gtk.FileChooserDialog(
            title="Seleccionar carpeta",
            parent=self,
            action=Gtk.FileChooserAction.SELECT_FOLDER
        )
        dialog.add_buttons(
            Gtk.STOCK_CANCEL, Gtk.ResponseType.CANCEL,
            Gtk.STOCK_OPEN, Gtk.ResponseType.OK
        )
        dialog.set_current_folder(self.folder_entry.get_text())

        if dialog.run() == Gtk.ResponseType.OK:
            self.folder_entry.set_text(dialog.get_filename())
        dialog.destroy()

    def save_settings(self):
        self.config.set("output_folder", self.folder_entry.get_text())
        self.config.set("selected_monitor", int(self.monitor_combo.get_active_id() or 0))
        self.config.set("record_mic", self.mic_check.get_active())
        self.config.set("selected_mic", self.mic_combo.get_active_id() or "")
        self.config.set("record_system_audio", self.system_audio_check.get_active())
        self.config.set("video_quality", self.quality_combo.get_active_id())
        self.config.set("fps", int(self.fps_combo.get_active_id() or 30))

        Path(self.folder_entry.get_text()).mkdir(parents=True, exist_ok=True)


class RecorderApp:
    """Aplicación principal con AppIndicator"""

    def __init__(self):
        self.config = Config()
        self.recorder = ScreenRecorder(self.config)
        self.recording_start_time = None

        # Crear indicador
        self.indicator = AyatanaAppIndicator3.Indicator.new(
            "recorder-manager",
            "media-record",
            AyatanaAppIndicator3.IndicatorCategory.APPLICATION_STATUS
        )
        self.indicator.set_status(AyatanaAppIndicator3.IndicatorStatus.ACTIVE)

        self.build_menu()
        self.update_icon()

    def build_menu(self):
        menu = Gtk.Menu()

        # Grabar/Detener
        self.record_item = Gtk.MenuItem(label="Comenzar Grabación")
        self.record_item.connect("activate", self.toggle_recording)
        menu.append(self.record_item)

        menu.append(Gtk.SeparatorMenuItem())

        # Estado
        self.status_item = Gtk.MenuItem(label="Estado: Listo")
        self.status_item.set_sensitive(False)
        menu.append(self.status_item)

        menu.append(Gtk.SeparatorMenuItem())

        # Configuración
        settings_item = Gtk.MenuItem(label="Configuración...")
        settings_item.connect("activate", self.show_settings)
        menu.append(settings_item)

        # Abrir carpeta
        folder_item = Gtk.MenuItem(label="Abrir carpeta de grabaciones")
        folder_item.connect("activate", self.open_folder)
        menu.append(folder_item)

        menu.append(Gtk.SeparatorMenuItem())

        # Salir
        quit_item = Gtk.MenuItem(label="Salir")
        quit_item.connect("activate", self.quit)
        menu.append(quit_item)

        menu.show_all()
        self.indicator.set_menu(menu)

    def update_icon(self):
        if self.recorder.is_recording:
            self.indicator.set_icon_full("media-playback-stop", "Grabando")
        else:
            self.indicator.set_icon_full("media-record", "Listo")

    def toggle_recording(self, widget):
        if self.recorder.is_recording:
            success, message = self.recorder.stop_recording()
            self.record_item.set_label("Comenzar Grabación")
            self.status_item.set_label("Estado: Listo")
            self.show_notification("Grabación Detenida", f"Guardado en: {message}")
        else:
            success, message = self.recorder.start_recording()
            if success:
                self.recording_start_time = datetime.now()
                self.record_item.set_label("Detener Grabación")
                GLib.timeout_add_seconds(1, self.update_status)
                self.show_notification("Grabación Iniciada", f"Guardando en: {message}")
            else:
                self.show_notification("Error", message)

        self.update_icon()

    def update_status(self):
        if not self.recorder.is_recording:
            return False

        elapsed = datetime.now() - self.recording_start_time
        minutes = int(elapsed.total_seconds() // 60)
        seconds = int(elapsed.total_seconds() % 60)
        self.status_item.set_label(f"Grabando: {minutes:02d}:{seconds:02d}")
        return True

    def show_settings(self, widget):
        if self.recorder.is_recording:
            self.show_notification("Aviso", "No puedes cambiar la configuración mientras grabas")
            return

        dialog = SettingsDialog(None, self.config, self.recorder)
        response = dialog.run()
        if response == Gtk.ResponseType.OK:
            dialog.save_settings()
        dialog.destroy()

    def open_folder(self, widget):
        folder = self.config.get("output_folder")
        Path(folder).mkdir(parents=True, exist_ok=True)
        subprocess.run(["xdg-open", folder])

    def show_notification(self, title, message):
        try:
            subprocess.run(["notify-send", title, message], timeout=5)
        except:
            pass

    def quit(self, widget):
        if self.recorder.is_recording:
            self.recorder.stop_recording()
        Gtk.main_quit()

    def run(self):
        Gtk.main()


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    signal.signal(signal.SIGTERM, signal.SIG_DFL)

    app = RecorderApp()
    app.show_notification("Recorder Manager", "Aplicación lista")
    app.run()


if __name__ == "__main__":
    main()
