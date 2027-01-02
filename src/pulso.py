#!/usr/bin/env python3
"""Pulso: overlay de desempenho.  pulso | pulso --config | pulso --toggle"""
import json
import re
import subprocess
import sys
import time
from collections import deque
from ctypes import CDLL
from pathlib import Path

CONFIG = Path.home() / ".config/pulso/config.json"
FPS = Path.home() / ".cache/pulso/fps"
ITEMS = {"fps": "FPS e gráfico", "ms": "Frametime em ms (junto do FPS)", "cpu": "CPU", "gpu": "GPU",
         "vram": "VRAM", "ram": "RAM", "temps": "Temperaturas",
         "names": "Nome do processador e da placa"}


def read(path, default=""):
    try:
        return Path(path).read_text().strip()
    except OSError:
        return default


def load():
    cfg = {key: True for key in ITEMS}
    cfg.update(visible=True, right=False, key="Meta+F12", next_key="Meta+F11", auto=True, opacity=82, layout="cartao", bottom=False, cpu_name="", gpu_name="")
    try:
        cfg.update(json.loads(read(CONFIG)))
    except ValueError:
        pass
    return cfg


def save(cfg):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_suffix(".tmp")
    tmp.write_text(json.dumps(cfg, indent=2))
    tmp.replace(CONFIG)


if "--toggle" in sys.argv:
    c = load()
    c["visible"] = not c["visible"]
    save(c)
    sys.exit()

LAYOUTS = {"cartao": "Cartão (completo, com gráfico)",
           "barra": "Barra horizontal", "minimo": "Mínimo (FPS e temperaturas)",
           "classico": "Clássico (estilo RivaTuner, sem fundo)",
           "grande": "Grande (só FPS)", "vertical": "Vertical estreito",
           "terminal": "Terminal"}

if "--next-layout" in sys.argv:
    c = load()
    order = list(LAYOUTS)
    c["layout"] = order[(order.index(c["layout"]) + 1) % len(order)]
    save(c)
    sys.exit()

CDLL("libgtk4-layer-shell.so")  # precisa carregar antes do GTK
import cairo
import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Gtk4LayerShell", "1.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Gtk4LayerShell as Layer


class Sensors:
    def __init__(self):
        self.last = (0, 0)
        m = re.search(r"model name\s*:\s*(.+)", read("/proc/cpuinfo"))
        self.cpu_name = re.sub(r"\(R\)|\(TM\)| \d+-Core Processor| CPU| @.*| with .*",
                               "", m[1]) if m else "Processador"
        hw = [p for p in Path("/sys/class/hwmon").glob("hwmon*")
              if read(p / "name") in ("k10temp", "zenpower", "coretemp")]
        self.cpu_hw = hw[0] / "temp1_input" if hw else None
        amd = [p.parent for p in Path("/sys/class/drm").glob("card*/device/gpu_busy_percent")]
        self.amd = max(amd, key=lambda p: int(read(p / "mem_info_vram_total", "0")), default=None)
        self.gpu_name = "Placa de vídeo"
        for line in self.run("lspci").splitlines():
            if re.search("VGA|3D|Display", line):
                found = re.findall(r"\[([^\]]+)\]", line)
                if found:
                    self.gpu_name = found[-1]
                    if "NVIDIA" in line:
                        break

    def run(self, *cmd):
        try:
            return subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=2, check=True).stdout
        except (OSError, subprocess.SubprocessError):
            return ""

    def cpu(self):
        values = [int(v) for v in read("/proc/stat").split("\n")[0].split()[1:9]]
        total, idle = sum(values), values[3] + values[4]
        dt, di = total - self.last[0], idle - self.last[1]
        self.last = (total, idle)
        temp = int(read(self.cpu_hw, "0")) // 1000 if self.cpu_hw else 0
        return (100 * (dt - di) / dt if dt else 0), temp or None

    def ram(self):
        info = dict(line.split(":") for line in read("/proc/meminfo").splitlines())
        total = int(info["MemTotal"].split()[0])
        free = int(info["MemAvailable"].split()[0])
        return (total - free) / 1048576, total / 1048576

    def gpu(self):
        """(uso %, temperatura, VRAM usada GiB, VRAM total GiB)"""
        out = self.run("nvidia-smi", "--format=csv,noheader,nounits",
                       "--query-gpu=utilization.gpu,temperature.gpu,memory.used,memory.total")
        try:
            u, t, used, total = (float(v) for v in out.splitlines()[0].split(","))
            return u, int(t), used / 1024, total / 1024
        except (ValueError, IndexError):
            pass
        if not self.amd:
            return None, None, None, None
        temps = list(self.amd.glob("hwmon/hwmon*/temp1_input"))
        temp = int(read(temps[0], "0")) // 1000 if temps else None
        return (float(read(self.amd / "gpu_busy_percent", "0")), temp,
                int(read(self.amd / "mem_info_vram_used", "0")) / 2**30,
                int(read(self.amd / "mem_info_vram_total", "0")) / 2**30)


CSS = """
window.pulso { color: #f1eefc; border-radius: 4px 14px 14px 4px; }
.fps { font-size: 34px; font-weight: 800; color: #ffb547; }
.compact .fps { font-size: 22px; }
.line { font-size: 14px; font-feature-settings: "tnum"; }
.classico label { font-family: monospace; font-weight: 700; }
.classico .fps { font-size: 20px; }
.grande .fps { font-size: 64px; }
.vertical .fps { font-size: 20px; }
.vertical .line { font-size: 13px; }
.terminal label { font-family: monospace; }
.terminal .fps { font-size: 16px; }
"""


def background(opacity, layout):
    """CSS do fundo: 0 some por completo; o layout Clássico nunca tem fundo."""
    alpha = 0 if layout == "classico" else opacity / 100
    edge = min(1, alpha * 3)
    return (f"window.pulso {{ background: rgba(24,20,44,{alpha:.2f}); "
            f"border-left: 3px solid rgba(255,181,71,{edge:.2f}); box-shadow: none; }}")


def stacked(cfg, sensors, cpu, ctemp, use, gtemp, vused, vtotal, ram, total, t, esc):
    """Linhas dos layouts Clássico, Vertical e Terminal."""
    layout = cfg["layout"]
    gpu = "--" if use is None else f"{use:.0f}%"
    rows = []
    if cfg["cpu"]:
        rows.append(("CPU", f"{cpu:.0f}%{t(ctemp)}", cfg["cpu_name"] or sensors.cpu_name))
    if cfg["gpu"]:
        rows.append(("GPU", f"{gpu}{t(gtemp)}", cfg["gpu_name"] or sensors.gpu_name))
    if cfg["vram"] and vtotal:
        rows.append(("VRAM", f"{vused:.1f} GB", None))
    if cfg["ram"]:
        rows.append(("RAM", f"{ram:.1f} GB", None))
    lines = []
    for label, value, name in rows:
        if layout == "vertical":
            lines.append(f'<span foreground="#ffb547" size="80%">{label}</span>\n<b>{value.strip()}</b>')
            continue
        if cfg["names"] and name:
            lines.append(f'<span size="85%">{esc(name)}</span>')
        if layout == "terminal":
            lines.append(f"{label.lower():<5}: {value}")
        else:
            lines.append(f'<span foreground="#ffb547">{label:<5}</span>{value}')
    return lines


def heat(t):
    if t is None:
        return ""
    color = "#7fe0c3" if t < 65 else "#ffb547" if t < 82 else "#ff5d73"
    return f'  <span foreground="{color}">{t} °C</span>'


def overlay(app):
    sensors, history = Sensors(), deque([0] * 60, maxlen=60)
    win = Gtk.ApplicationWindow(application=app, title="Pulso")
    win.add_css_class("pulso")
    Layer.init_for_window(win)
    Layer.set_layer(win, Layer.Layer.OVERLAY)
    for edge in (Layer.Edge.TOP, Layer.Edge.BOTTOM, Layer.Edge.LEFT, Layer.Edge.RIGHT):
        Layer.set_margin(win, edge, 16)
    # cliques atravessam o overlay e vão para o jogo
    win.connect("map", lambda w: w.get_surface().set_input_region(cairo.Region()))

    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
    for side in ("top", "bottom", "start", "end"):
        getattr(box, f"set_margin_{side}")(12)
    fps = Gtk.Label(xalign=0)
    fps.add_css_class("fps")
    graph = Gtk.DrawingArea(content_width=220, content_height=30)

    def draw(_, cr, w, h):
        top = max(max(history), 60)
        cr.set_source_rgb(1, .71, .28)
        cr.set_line_width(1.5)
        for i, value in enumerate(history):
            cr.line_to(i * w / 59, h - 1 - value / top * (h - 2))
        cr.stroke()

    graph.set_draw_func(draw)
    text = Gtk.Label(xalign=0, use_markup=True)
    text.add_css_class("line")
    for widget in (fps, graph, text):
        box.append(widget)
    win.set_child(box)

    last = [None]
    shade, shade_css = Gtk.CssProvider(), [None]
    Gtk.StyleContext.add_provider_for_display(
        Gdk.Display.get_default(), shade, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION + 1)

    def tick():
        cfg = load()
        layout = cfg["layout"]
        Layer.set_anchor(win, Layer.Edge.TOP, not cfg["bottom"])
        Layer.set_anchor(win, Layer.Edge.BOTTOM, cfg["bottom"])
        if layout != last[0]:
            last[0] = layout
            bar = layout == "barra"
            box.set_orientation(Gtk.Orientation.HORIZONTAL if bar else Gtk.Orientation.VERTICAL)
            box.set_spacing(18 if bar else 2)
            for name in ("compact", "classico", "grande", "vertical", "terminal"):
                win.remove_css_class(name)
            if layout != "cartao":
                win.add_css_class("compact")
                win.add_css_class(layout)
            win.set_default_size(1, 1)  # recalcula o tamanho
        Layer.set_anchor(win, Layer.Edge.LEFT, not cfg["right"])
        Layer.set_anchor(win, Layer.Edge.RIGHT, cfg["right"])
        css = background(cfg["opacity"], layout)
        if css != shade_css[0]:
            shade_css[0] = css
            shade.load_from_string(css)
        cpu, ctemp = sensors.cpu()
        fresh = FPS.exists() and time.time() - FPS.stat().st_mtime < 3
        data = read(FPS).split() if fresh else []
        value = int(data[0]) if data else 0
        history.append(value)
        label = f"{value} FPS" if value else "-- FPS"
        if cfg["ms"] and len(data) > 2:
            peak = f" (pico {data[2]})" if layout in ("cartao", "classico") else ""
            label += f'  <span size="55%">{data[1]} ms{peak}</span>'
        fps.set_markup(label)
        fps.set_visible(cfg["fps"])
        graph.set_visible(cfg["fps"] and layout == "cartao")
        graph.queue_draw()
        if not cfg["visible"] or not fresh:
            win.set_visible(False)
            return True
        use, gtemp, vused, vtotal = sensors.gpu()
        ram, total = sensors.ram()
        t = heat if cfg["temps"] else lambda _: ""
        esc = GLib.markup_escape_text
        lines = []
        if cfg["names"]:
            lines += [f'<b>{esc(cfg["cpu_name"] or sensors.cpu_name)}</b>']
        if cfg["cpu"]:
            lines += [f"CPU  {cpu:.0f}%{t(ctemp)}"]
        if cfg["names"]:
            lines += [f'<b>{esc(cfg["gpu_name"] or sensors.gpu_name)}</b>']
        if cfg["gpu"]:
            lines += [f"GPU  {'--' if use is None else f'{use:.0f}%'}{t(gtemp)}"]
        if cfg["vram"] and vtotal:
            lines += [f"VRAM  {vused:.1f} / {vtotal:.1f} GB"]
        if cfg["ram"]:
            lines += [f"RAM  {ram:.1f} / {total:.1f} GB"]
        if layout == "minimo":
            lines = []
            if cfg["cpu"]:
                lines.append(f"CPU{t(ctemp) or f'  {cpu:.0f}%'}")
            if cfg["gpu"]:
                lines.append(f"GPU{t(gtemp) or ('  --' if use is None else f'  {use:.0f}%')}")
        if layout in ("classico", "vertical", "terminal"):
            lines = stacked(cfg, sensors, cpu, ctemp, use, gtemp, vused, vtotal,
                            ram, total, t, esc)
        text.set_visible(layout != "grande")
        text.set_markup(("    " if layout in ("barra", "minimo") else "\n").join(lines))
        win.set_visible(True)
        return True

    tick()
    GLib.timeout_add(1000, tick)
    app.hold()


def key_name(keyval, state):
    name = Gdk.keyval_name(Gdk.keyval_to_upper(keyval)) or ""
    special = {"Insert": "Ins", "Delete": "Del", "Home": "Home", "End": "End",
               "Pause": "Pause", "Scroll_Lock": "ScrollLock"}
    fkey = re.fullmatch(r"F\d{1,2}", name)
    if not (fkey or name in special or (len(name) == 1 and name.isalnum())):
        return None
    mods = [text for mask, text in (
        (Gdk.ModifierType.SUPER_MASK, "Meta"), (Gdk.ModifierType.CONTROL_MASK, "Ctrl"),
        (Gdk.ModifierType.ALT_MASK, "Alt"), (Gdk.ModifierType.SHIFT_MASK, "Shift"))
        if state & mask]
    if len(name) == 1 and not set(mods) - {"Shift"}:
        return None  # letra sozinha atrapalharia a digitação
    return "+".join(mods + [special.get(name, name)])


def qt_key(key):
    mods = {"Shift": 0x02000000, "Ctrl": 0x04000000, "Alt": 0x08000000, "Meta": 0x10000000}
    special = {"Home": 0x01000010, "End": 0x01000011, "Ins": 0x01000006,
               "Del": 0x01000007, "Pause": 0x01000008, "ScrollLock": 0x01000026}
    *held, name = key.split("+")
    if name in special:
        code = special[name]
    elif len(name) > 1:
        code = 0x01000030 + int(name[1:]) - 1  # F1 a F35
    else:
        code = ord(name)
    return code + sum(mods[m] for m in held)


def set_shortcut(key, name="pulso-toggle", title="Pulso (ligar/desligar)"):
    """Registra o atalho direto no KDE via D-Bus. Devolve "" ou o motivo da falha."""
    action = [f"{name}.desktop", "_launch", title, title]
    try:
        subprocess.run(["kbuildsycoca6"], capture_output=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)

        def call(method, args):
            return bus.call_sync("org.kde.kglobalaccel", "/kglobalaccel",
                                 "org.kde.KGlobalAccel", method, args, None,
                                 Gio.DBusCallFlags.NONE, 5000, None)

        code = qt_key(key)
        call("doRegister", GLib.Variant("(as)", (action,)))
        call("setForeignShortcutKeys",
             GLib.Variant("(asa(ai))", (action, [([code, 0, 0, 0],)])))
        saved = call("shortcutKeys", GLib.Variant("(as)", (action,))).unpack()[0]
        if any(code in sequence[0] for sequence in saved):
            entry = Path.home() / f".local/share/applications/{name}.desktop"
            if entry.exists():
                entry.write_text(re.sub(r"(?m)^X-KDE-Shortcuts=.*$",
                                        f"X-KDE-Shortcuts={key}", entry.read_text()))
            return ""
        return "O KDE recusou a tecla (talvez já esteja em uso)"
    except GLib.Error as error:
        print("Atalho:", error.message, file=sys.stderr)
        return error.message


def apply_auto(enabled):
    """Liga ou desliga a abertura automática do overlay nos jogos."""
    flag = CONFIG.with_name("auto")
    start = Path.home() / ".config/autostart/pulso.desktop"
    launcher = Path.home() / ".local/bin/pulso"
    if not enabled:
        flag.unlink(missing_ok=True)
        start.unlink(missing_ok=True)
        return
    flag.parent.mkdir(parents=True, exist_ok=True)
    flag.touch()
    start.parent.mkdir(parents=True, exist_ok=True)
    start.write_text(f"[Desktop Entry]\nType=Application\nName=Pulso\nExec={launcher}\n")
    # fica em segundo plano, invisível até um jogo gerar quadros
    subprocess.Popen([str(launcher)], start_new_session=True,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def settings(app):
    cfg = load()
    win = Gtk.ApplicationWindow(application=app, title="Pulso: configurações")
    box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
    for side in ("top", "bottom", "start", "end"):
        getattr(box, f"set_margin_{side}")(18)

    def update(key, value):
        current = load()
        current[key] = value
        save(current)

    apply_auto(cfg["auto"])
    auto = Gtk.CheckButton(label="Abrir sozinho nos jogos", active=cfg["auto"])

    def auto_changed(w):
        update("auto", w.get_active())
        apply_auto(w.get_active())

    auto.connect("toggled", auto_changed)
    box.append(auto)

    options = {"visible": "Overlay ativado", **ITEMS, "right": "Canto direito", "bottom": "Parte de baixo da tela"}
    for key, label in options.items():
        check = Gtk.CheckButton(label=label, active=cfg[key])
        check.connect("toggled", lambda w, k=key: update(k, w.get_active()))
        box.append(check)
    for key, hint in (("cpu_name", "Nome do processador (vazio = automático)"),
                      ("gpu_name", "Nome da placa (vazio = automático)")):
        entry = Gtk.Entry(text=cfg[key], placeholder_text=hint, width_chars=38)
        entry.connect("changed", lambda w, k=key: update(k, w.get_text()))
        box.append(entry)
    layouts = LAYOUTS
    keys_list = list(layouts)
    choice = Gtk.DropDown.new_from_strings(list(layouts.values()))
    choice.set_selected(keys_list.index(cfg["layout"]))
    choice.connect("notify::selected",
                   lambda w, _: update("layout", keys_list[w.get_selected()]))
    box.append(Gtk.Label(label="Layout", xalign=0))
    box.append(choice)

    scale = Gtk.Scale.new_with_range(Gtk.Orientation.HORIZONTAL, 0, 100, 1)
    scale.set_draw_value(True)
    scale.set_value(cfg["opacity"])
    scale.connect("value-changed", lambda w: update("opacity", int(w.get_value())))
    box.append(Gtk.Label(label="Intensidade do fundo (0 = sem fundo)", xalign=0))
    box.append(scale)

    shortcuts = {
        "key": ("Atalho para ligar/desligar", "pulso-toggle", "Pulso (ligar/desligar)"),
        "next_key": ("Atalho para trocar o layout", "pulso-layout", "Pulso (trocar layout)"),
    }
    buttons = {}
    status = Gtk.Label(xalign=0, wrap=True, max_width_chars=40, selectable=True)
    waiting = [None]

    def show(field):
        buttons[field].set_label(f"{shortcuts[field][0]}: {load()[field]}")

    def listen(_, field):
        if waiting[0]:
            show(waiting[0])
        waiting[0] = field
        buttons[field].set_label("Pressione a tecla (Esc cancela)")

    def pressed(_, keyval, _code, state):
        field = waiting[0]
        if not field:
            return False
        if keyval != Gdk.KEY_Escape:
            key = key_name(keyval, state)
            if not key:
                status.set_text("Use F1 a F12, ou Ctrl/Alt/Meta + letra")
                return True
            if any(load()[other] == key for other in shortcuts if other != field):
                status.set_text("Essa tecla já está no outro atalho")
                return True
            error = set_shortcut(key, *shortcuts[field][1:])
            if not error:
                update(field, key)
            status.set_text(error or "Atalho salvo")
        waiting[0] = None
        show(field)
        return True

    keys = Gtk.EventControllerKey()
    keys.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
    keys.connect("key-pressed", pressed)
    win.add_controller(keys)
    for field in shortcuts:
        buttons[field] = Gtk.Button()
        buttons[field].connect("clicked", listen, field)
        box.append(buttons[field])
        show(field)
    box.append(status)

    # mantém a lista em dia quando o layout muda pelo atalho
    def sync():
        if not win.get_visible():
            return False
        index = keys_list.index(load()["layout"])
        if choice.get_selected() != index:
            choice.set_selected(index)
        return True

    GLib.timeout_add(1000, sync)

    def closed(_):
        # sem o modo automático, fechar a janela encerra também o overlay
        if not load()["auto"]:
            subprocess.run(["pkill", "-f", r"pulso\.py$"])
        return False

    win.connect("close-request", closed)
    win.set_child(box)
    win.present()


config_mode = "--config" in sys.argv
app = Gtk.Application(application_id="br.nevesm5.pulso" + (".config" if config_mode else ""))


def activate(app):
    if app.get_windows():
        return
    if not config_mode:
        css = Gtk.CssProvider()
        css.load_from_string(CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    (settings if config_mode else overlay)(app)


app.connect("activate", activate)
app.run([])
