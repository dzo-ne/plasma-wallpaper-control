#!/usr/bin/env python3
"""
SPDX-FileCopyrightText: 2026 DZO <dragozeroone@hotmail.com>
SPDX-License-Identifier: GPL-3.0-or-later

Image quality benchmark: this plugin against Plasma's default wallpaper.

Generates test images larger than the screen, renders them with both wallpaper plugins on the GPU, and
compares the captured pixels with a floating-point Lanczos downscale. Prints a Markdown table.

Everything runs in an invisible KWin session with its own empty configuration and D-Bus session. Your
desktop, wallpaper and settings are neither read nor changed.

Needs: KDE Plasma 6 (Wayland), PyQt6 with QtQuick, Pillow, dbus-run-session.
"""

import argparse
import json
import math
import os
import random
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STOCK_COMPONENT = "plasma/wallpapers/org.kde.image/contents/ui/mediacomponent/StaticImageComponent.qml"
SCALES = {"1×": 1.0, "1.33×": 4 / 3, "1.5×": 1.5, "2×": 2.0, "3×": 3.0, "4×": 4.0}
FORMATS = ("jpg", "png")
PLUGINS = ("default", "ours")

# No service directories: nothing (portals, wallet, ...) gets started in the private session
DBUS_CONFIG = """<!DOCTYPE busconfig PUBLIC "-//freedesktop//DTD D-Bus Bus Configuration 1.0//EN"
 "http://www.freedesktop.org/standards/dbus/1.0/busconfig.dtd">
<busconfig><type>session</type><listen>unix:tmpdir=/tmp</listen>
<policy context="default"><allow send_destination="*" eavesdrop="true"/><allow eavesdrop="true"/><allow own="*"/></policy>
</busconfig>
"""

# Minimal stand-in for Plasma's WallpaperItem, which only exists inside plasmashell
WALLPAPER_ITEM = """import QtQuick
Item { property bool loading: false; property var configuration: null; signal openUrlRequested(url u) }
"""


# Requests the image at the same size as org.kde.image's main.qml does
STOCK_WALLPAPER = """import QtQuick
import "file://%s"
StaticImageComponent {
    sourceSize: Qt.size(width * Screen.devicePixelRatio, height * Screen.devicePixelRatio)
    fillMode: Image.PreserveAspectCrop
}
"""


def make_image(job):
    """Noise at several scales, thin lines and text. The same size always gives the same image."""
    from PIL import Image, ImageDraw, ImageFont
    path_base, w, h, screen_w = job
    rng = random.Random(1)

    def noise(nw, nh):
        return Image.frombytes("L", (nw, nh), rng.randbytes(nw * nh))

    gray = noise(w, h)
    for octave in (2, 4, 8, 32):
        layer = noise(w // octave + 1, h // octave + 1).resize((w, h), Image.Resampling.BICUBIC)
        gray = Image.blend(gray, layer, 0.45)
    img = Image.merge("RGB", (gray,) * 3)
    draw = ImageDraw.Draw(img)
    k = w / screen_w
    for _ in range(400):
        x, y = rng.random() * w, rng.random() * h
        draw.line((x, y, x + rng.uniform(-200, 200) * k, y + rng.uniform(-200, 200) * k),
                  fill=rng.choice(("black", "white", "red", "navy")), width=max(1, round(1.5 * k)))
    font = ImageFont.load_default(size=22 * k)
    for i in range(12):
        draw.text((60 * k, (60 + i * 40) * k), "Image quality test 0123456789 The quick brown fox", fill="white",
                  font=font, stroke_width=round(k), stroke_fill="black")
    img.save(path_base + ".png", compress_level=1)
    img.save(path_base + ".jpg", quality=95)


def render(plugin, image, output, width, height, work, scale):
    """Child process inside the private session: shows one wallpaper and captures the window (width x height pixels)."""
    from PyQt6.QtCore import QTimer, QUrl
    from PyQt6.QtGui import QGuiApplication, QSurfaceFormat
    from PyQt6.QtQuick import QQuickView, QSGRendererInterface

    fmt = QSurfaceFormat()  # 8 bits per channel; the default can be RGB565 here
    for setter in (fmt.setRedBufferSize, fmt.setGreenBufferSize, fmt.setBlueBufferSize, fmt.setAlphaBufferSize):
        setter(8)
    QSurfaceFormat.setDefaultFormat(fmt)

    app = QGuiApplication([])
    view = QQuickView()
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)
    view.resize(round(width / scale), round(height / scale))
    url = QUrl.fromLocalFile(image)
    if plugin == "default":
        qml = os.path.join(work, "stock.qml")
        view.setInitialProperties({"source": url})
    else:
        qml = os.path.join(work, "ours", "main.qml")
        view.setInitialProperties({"configuration": {
            "Image": url.toString(), "CropX": 0.0, "CropY": 0.0, "CropWidth": 1.0, "CropHeight": 1.0,
            "Rotation": 0, "FlipHorizontal": False, "FlipVertical": False, "FillMode": 1, "Color": "#000000"}})
    view.setSource(QUrl.fromLocalFile(qml))
    if view.status() != QQuickView.Status.Ready:
        sys.exit("\n".join(e.toString() for e in view.errors()) or f"Cannot load {qml}")
    view.show()

    # Capture once the image is loaded and any fade-in is over: two equal captures that are not one flat color
    state = {"last": None, "tries": 0}

    def capture():
        state["tries"] += 1
        if view.rendererInterface().graphicsApi() == QSGRendererInterface.GraphicsApi.Software:
            print("Qt Quick is using software rendering; this benchmark needs a GPU.", file=sys.stderr)
            app.exit(1)
            return
        if view.rootObject().property("imageReleased") is False:  # test the picture that stays, not the first one
            if state["tries"] > 60:
                print(f"Timed out: the image was never released for {image}", file=sys.stderr)
                app.exit(1)
            return
        shot = view.grabWindow()
        if (shot.width(), shot.height()) != (width, height):
            if state["tries"] > 60:
                print(f"Timed out: the window is {shot.width()}x{shot.height()} pixels; is the scale not supported?", file=sys.stderr)
                app.exit(1)
            return
        samples = {shot.pixel(x, y) for x in range(5, width, width // 20) for y in range(5, height, height // 20)}
        if len(samples) > 1 and shot == state["last"]:
            app.exit(0 if shot.save(output) else 1)
        elif state["tries"] > 60:
            print(f"Timed out: {plugin} showed no stable image for {image}", file=sys.stderr)
            app.exit(1)
        else:
            state["last"] = shot

    timer = QTimer()
    timer.setInterval(400)
    timer.timeout.connect(capture)
    timer.start()
    sys.exit(app.exec())


def find_stock_component():
    dirs = os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share"
    for d in dirs.split(":") + ["/usr/share"]:
        path = os.path.join(d, STOCK_COMPONENT)
        if os.path.isfile(path):
            return path
    return None


def compare(job):
    """Returns (detail in percent, PSNR in dB) of a capture against the ideal downscale."""
    from PIL import Image, ImageChops, ImageStat
    image, capture = job
    shot = Image.open(capture).convert("RGB")
    source = Image.open(image).convert("RGB")
    if source.size == shot.size:
        ideal = source
    else:
        # Per channel in floating point: 8-bit resizing rounds between its two passes and loses about 1% detail
        ideal = Image.merge("RGB", [c.convert("F").resize(shot.size, Image.Resampling.LANCZOS)
                                    .point(lambda v: v * 1 + 0.5).convert("L") for c in source.split()])

    def detail(img):
        """RMS difference between neighbouring pixels."""
        g = img.convert("L")
        return math.hypot(*(ImageStat.Stat(ImageChops.difference(g, ImageChops.offset(g, dx, dy))).rms[0]
                            for dx, dy in ((1, 0), (0, 1))))

    mse = sum(r * r for r in ImageStat.Stat(ImageChops.difference(shot, ideal)).rms) / 3
    return 100 * detail(shot) / detail(ideal), (math.inf if mse == 0 else 10 * math.log10(255 ** 2 / mse))


def run_session(work, width, height, jobs, scale):
    """Inside the private session: renders every image with both plugins."""
    if scale != 1:
        listing = subprocess.run(["kscreen-doctor", "--json"], capture_output=True, text=True, timeout=20).stdout
        name = json.loads(listing)["outputs"][0]["name"]
        subprocess.run(["kscreen-doctor", f"output.{name}.scale.{scale}"], timeout=20)

    def one(job):
        plugin, name, ext = job
        cmd = [sys.executable, os.path.abspath(__file__), "--internal-render", plugin,
               os.path.join(work, f"{name}.{ext}"), os.path.join(work, f"{plugin}-{name}-{ext}.png"),
               str(width), str(height), work, str(scale)]
        return subprocess.run(cmd).returncode
    with ThreadPoolExecutor(jobs) as pool:
        codes = list(pool.map(one, [(p, str(i), e) for i in range(len(SCALES)) for e in FORMATS for p in PLUGINS]))
    with open(os.path.join(work, "done"), "w") as f:
        f.write(str(sum(c != 0 for c in codes)))


def prepare_plugin(work):
    ui = os.path.join(REPO, "contents", "ui")
    dest = os.path.join(work, "ours")
    os.makedirs(dest)
    for name in ("rotation.js", "lanczos.frag.qsb"):
        shutil.copy(os.path.join(ui, name), dest)
    with open(os.path.join(ui, "main.qml"), encoding="utf-8") as f:
        source = f.read()
    with open(os.path.join(dest, "main.qml"), "w", encoding="utf-8") as f:
        f.write(source.replace("import org.kde.plasma.plasmoid\n", ""))
    with open(os.path.join(dest, "WallpaperItem.qml"), "w", encoding="utf-8") as f:
        f.write(WALLPAPER_ITEM)


def benchmark(width, height, jobs, work, scale):
    sizes = [(round(width * s), round(height * s)) for s in SCALES.values()]
    print("Generating test images...", file=sys.stderr)
    with ProcessPoolExecutor(jobs) as pool:
        list(pool.map(make_image, [(os.path.join(work, str(i)), w, h, width) for i, (w, h) in enumerate(sizes)]))
    prepare_plugin(work)
    with open(os.path.join(work, "stock.qml"), "w", encoding="utf-8") as f:
        f.write(STOCK_WALLPAPER % os.path.dirname(find_stock_component()))

    print("Rendering in an invisible session...", file=sys.stderr)
    runtime = {"XDG_CONFIG_HOME": "config", "XDG_CACHE_HOME": "cache", "XDG_DATA_HOME": "data", "XDG_STATE_HOME": "state"}
    env = dict(os.environ, QT_WAYLAND_DISABLE_WINDOWDECORATION="1")
    for key in ("DISPLAY", "WAYLAND_DISPLAY", "QT_SCALE_FACTOR", "QT_QUICK_BACKEND", "QT_QPA_PLATFORM"):
        env.pop(key, None)
    for key, name in runtime.items():
        env[key] = os.path.join(work, name)
        os.makedirs(env[key])
    dbus_config = os.path.join(work, "dbus.conf")
    with open(dbus_config, "w") as f:
        f.write(DBUS_CONFIG)
    launcher = os.path.join(work, "session.sh")
    with open(launcher, "w") as f:
        f.write('#!/bin/sh\nexport QT_QPA_PLATFORM=wayland\n'
                f'exec "{sys.executable}" "{os.path.abspath(__file__)}" --internal-session "{work}" {width} {height} {jobs} {scale}\n')
    os.chmod(launcher, 0o755)
    log_path = os.path.join(work, "session.log")
    with open(log_path, "w") as log:
        subprocess.run(["dbus-run-session", "--config-file", dbus_config, "--", "kwin_wayland", "--virtual",
                        "--no-lockscreen", "--width", str(width + 200), "--height", str(height + 200),
                        "--socket", f"quality-benchmark-{os.getpid()}", "--exit-with-session", launcher],
                       env=env, stdout=log, stderr=log, timeout=300)
    done = os.path.join(work, "done")
    if not os.path.isfile(done) or open(done).read() != "0":
        with open(log_path, errors="replace") as log:
            sys.exit("Rendering failed:\n" + "".join(log.readlines()[-20:]))

    print("Comparing...", file=sys.stderr)
    keys = [(i, e, p) for i in range(len(sizes)) for e in FORMATS for p in PLUGINS]
    with ProcessPoolExecutor(jobs) as pool:
        results = dict(zip(keys, pool.map(compare, [(os.path.join(work, f"{i}.{e}"), os.path.join(work, f"{p}-{i}-{e}.png"))
                                                    for i, e, p in keys])))

    def cell(i, e, p):
        detail, psnr = results[i, e, p]
        return "pixel-exact" if psnr == math.inf else f"{detail:.0f}% ({psnr:.0f} dB)"

    print(f"Fine detail kept on a {width}×{height} screen at {scale * 100:g}% scale (100% detail is ideal), and PSNR (higher is closer to ideal):\n")
    print("| Image size vs. screen | Plasma default, JPEG | Plasma default, PNG | Wallpaper Control, JPEG | Wallpaper Control, PNG |")
    print("|---|---|---|---|---|")
    for i, (label, (w, h)) in enumerate(zip(SCALES, sizes)):
        print(f"| {label} ({w}×{h}) | " + " | ".join(cell(i, e, p) for p in PLUGINS for e in FORMATS) + " |")


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--internal-render":
        plugin, image, output, width, height, work, scale = sys.argv[2:]
        render(plugin, image, output, int(width), int(height), work, float(scale))
    if len(sys.argv) > 1 and sys.argv[1] == "--internal-session":
        work, width, height, jobs, scale = sys.argv[2:]
        run_session(work, int(width), int(height), int(jobs), float(scale))
        return

    parser = argparse.ArgumentParser(description="Compare this plugin's image quality with Plasma's default wallpaper. "
                                                 "Runs in an invisible session; your desktop is not touched.")
    parser.add_argument("--size", default="1920x1080", metavar="WxH", help="screen size to test (default: %(default)s)")
    parser.add_argument("--scale", type=float, default=1.0, metavar="FACTOR", help="display scale, such as 1.25 or 1.5 (default: 1)")
    parser.add_argument("--jobs", type=int, default=min(4, os.cpu_count() or 1), help="parallel jobs (default: %(default)s)")
    parser.add_argument("--keep", metavar="DIR", help="keep the test images and captures in this new directory")
    args = parser.parse_args()
    try:
        width, height = (int(v) for v in args.size.lower().split("x"))
        if width < 320 or height < 200:
            raise ValueError
    except ValueError:
        parser.error("--size must look like 1920x1080")

    if not 1 <= args.scale <= 3 or any(abs(v / args.scale - round(v / args.scale)) > 1e-6 for v in (width, height)):
        parser.error("--scale must be between 1 and 3 and divide the screen size into whole numbers")

    tools = ["dbus-run-session", "kwin_wayland"] + (["kscreen-doctor"] if args.scale != 1 else [])
    missing = [tool for tool in tools if not shutil.which(tool)]
    try:
        import PIL.Image, PyQt6.QtQuick  # noqa: F401,E401
    except ImportError as e:
        missing.append(e.name or str(e))
    if not find_stock_component():
        missing.append("Plasma's default wallpaper plugin (org.kde.image)")
    if missing:
        sys.exit("Missing: " + ", ".join(missing))

    if args.keep:
        work = os.path.abspath(args.keep)
        os.makedirs(work)  # fails if it exists, so nothing gets overwritten
        benchmark(width, height, max(1, args.jobs), work, args.scale)
    else:
        with tempfile.TemporaryDirectory(prefix="quality-benchmark-") as work:
            benchmark(width, height, max(1, args.jobs), work, args.scale)


if __name__ == "__main__":
    main()
