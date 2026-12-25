#!/usr/bin/env python3
"""
Interactive / functional unit test for the interactive crop math logic
and property updates in config.qml.
"""

import test_env  # first: keeps the tests away from your settings
import sys
import os
from PyQt6.QtWidgets import QApplication
from PyQt6.QtTest import QTest
from PyQt6.QtQml import QQmlApplicationEngine, QQmlComponent
from PyQt6.QtCore import QUrl, QTimer
from PyQt6.QtGui import QImage, QColor, QPainter
from PyQt6.QtQuick import QQuickWindow, QQuickItem

def create_dummy_images():
    # 1. 16:9 3840x2160
    img1 = QImage(3840, 2160, QImage.Format.Format_ARGB32)
    img1.fill(QColor("#204a87"))
    p = QPainter(img1)
    p.setPen(QColor("#ffffff"))
    p.drawText(100, 200, "3840x2160 Sample")
    p.end()
    img1.save("/tmp/wallpaper_sample_16_9.png")

    # 2. Portrait 1080x1920
    img2 = QImage(1080, 1920, QImage.Format.Format_ARGB32)
    img2.fill(QColor("#ce5c00"))
    img2.save("/tmp/wallpaper_sample_portrait.png")

ROTATION_PROBE_QML = """
import QtQuick
import "rotation.js" as Rot
QtObject {
    function project(crop, delta) { return JSON.stringify(Rot.projectCrop(JSON.parse(crop), delta)); }
    function toRaw(crop, rot, flipH, flipV) { return JSON.stringify(Rot.cropToRaw(JSON.parse(crop), rot, flipH, flipV)); }
    function flip(crop, h, v) { return JSON.stringify(Rot.flipCrop(JSON.parse(crop), h, v)); }
    function toggle(flipH, flipV, rot, horizontally) { return JSON.stringify(Rot.toggleFlip(flipH, flipV, rot, horizontally)); }
    function size(iw, ih, rot) { return JSON.stringify(Rot.rotatedSize(iw, ih, rot)); }
    function rotate(crop, delta, iw, ih, aspect) { return JSON.stringify(Rot.rotateCrop(JSON.parse(crop), delta, iw, ih, aspect)); }
    function box(crop, iw, ih, ow, oh, stretch) {
        const b = Rot.fitBox(JSON.parse(crop), iw, ih, ow, oh, stretch);
        return JSON.stringify([b.x * iw, b.y * ih, b.width * iw, b.height * ih]);
    }
    function norm(rot) { return Rot.normalizeRotation(rot); }
}
"""

def test_rotation_logic(engine):
    import json
    import tempfile
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "bin"))
    from PIL import Image
    from set_wallpaper import export_cropped_image

    print("\n--- Running rotation.js tests ---")
    component = QQmlComponent(engine)
    component.setData(ROTATION_PROBE_QML.encode(), QUrl.fromLocalFile(os.path.abspath("contents/ui/probe.qml")))
    probe = component.create()
    assert probe is not None, [e.toString() for e in component.errors()]

    def project(crop, delta):
        return json.loads(probe.project(json.dumps(crop), delta))

    def to_raw(crop, rot, flip_h=False, flip_v=False):
        return json.loads(probe.toRaw(json.dumps(crop), rot, flip_h, flip_v))

    def close(a, b):
        return all(abs(a[k] - b[k]) < 1e-9 for k in ("x", "y", "width", "height"))

    # normalization and rotated size
    assert [probe.norm(v) for v in (0, 90, 180, 270, 360, -90, 450, 44, 46)] == [0, 90, 180, 270, 0, 270, 90, 0, 90]
    assert json.loads(probe.size(400, 200, 0)) == {"width": 400, "height": 200}
    assert json.loads(probe.size(400, 200, 90)) == {"width": 200, "height": 400}
    assert json.loads(probe.size(400, 200, 180)) == {"width": 400, "height": 200}
    assert json.loads(probe.size(400, 200, 270)) == {"width": 200, "height": 400}

    # fitBox: source pixels shown on an output of the given size
    def box(c, *args):
        return json.loads(probe.box(json.dumps(dict(zip(("x", "y", "width", "height"), c))), *args))
    def near(a, b):
        return all(abs(p - q) < 1e-6 for p, q in zip(a, b))
    full = (0, 0, 1, 1)
    assert near(box(full, 3840, 2160, 1920, 1080, False), (0, 0, 3840, 2160))
    assert near(box(full, 3000, 3000, 1920, 1080, False), (0, 656.25, 3000, 1687.5))  # centred cover
    assert near(box(full, 3000, 3000, 1920, 1080, True), (0, 0, 3000, 3000))
    # within 2 pixels of the output size: whole pixels at scale 1
    near_1to1 = (100.4 / 3840, 50.6 / 2160, 1921 / 3840, 1080.5 / 2160)
    x, y, bw, bh = box(near_1to1, 3840, 2160, 1920, 1080, False)
    assert near((bw, bh), (1920, 1080)) and near((x, y), (round(x), round(y))), (x, y, bw, bh)
    assert os.path.isfile("contents/ui/lanczos.frag.qsb")
    print("[✓] fitBox covers the output and snaps near-1:1 crops to whole pixels")

    crop = {"x": 0.1, "y": 0.2, "width": 0.5, "height": 0.3}
    # exact projection formulas
    assert close(project(crop, 90), {"x": 1 - 0.2 - 0.3, "y": 0.1, "width": 0.3, "height": 0.5})
    assert close(project(crop, -90), {"x": 0.2, "y": 1 - 0.1 - 0.5, "width": 0.3, "height": 0.5})
    assert close(project(crop, 270), project(crop, -90))
    assert close(project(crop, 180), {"x": 0.4, "y": 0.5, "width": 0.5, "height": 0.3})
    # 4 projections of 90 degrees (either direction) return the original crop
    for delta in (90, -90):
        cur = crop
        for _ in range(4):
            cur = project(cur, delta)
        assert close(cur, crop), f"4 x {delta} did not return the original crop: {cur}"
    assert close(project(project(crop, 180), 180), crop)
    print("[✓] projectCrop formulas and 4-step round trip")

    # rotateCrop
    def rotate(c, delta, iw, ih, aspect):
        return json.loads(probe.rotate(json.dumps(c), delta, iw, ih, aspect))

    def in_bounds(c):
        return (c["x"] >= -1e-12 and c["y"] >= -1e-12
                and c["x"] + c["width"] <= 1 + 1e-12 and c["y"] + c["height"] <= 1 + 1e-12)

    def centre(c):
        return (c["x"] + c["width"] / 2, c["y"] + c["height"] / 2)

    def pix_aspect(c, iw, ih):
        return (c["width"] * iw) / (c["height"] * ih)

    def fills(c):
        # largest box that fits: spans the full width or the full height
        return abs(c["width"] - 1.0) < 1e-9 or abs(c["height"] - 1.0) < 1e-9

    def clamp_centre(p, half):
        return max(half, min(1 - half, p))

    # 180 degrees is the exact projection in every mode
    for aspect in (0, 16 / 9):
        assert close(rotate(crop, 180, 4000, 2000, aspect), project(crop, 180))

    # Quarter turns, free (aspect 0) and locked: aspect kept, grown to the largest fit (full width
    # here), placed around the projected centre and only shifted as far as needed
    iw0, ih0 = 4000, 3000
    wide = {"x": 0.3, "y": 0.35, "width": 0.4, "height": 0.4 * iw0 / ih0 * 9 / 16}  # 16:9 pixel box
    assert abs(pix_aspect(wide, iw0, ih0) - 16 / 9) < 1e-9
    for aspect, expected in ((0, 16 / 9), (16 / 9, 16 / 9), (4 / 3, 4 / 3)):
        for delta in (90, -90):
            res = rotate(wide, delta, iw0, ih0, aspect)
            proj = project(wide, delta)
            assert abs(pix_aspect(res, ih0, iw0) - expected) < 1e-9, (aspect, delta, res)
            cx, cy = centre(res)
            pcx, pcy = centre(proj)
            assert abs(res["width"] - 1.0) < 1e-9, (aspect, delta, res)  # fits to width
            assert abs(cx - clamp_centre(pcx, res["width"] / 2)) < 1e-9, (aspect, delta, res)
            assert abs(cy - clamp_centre(pcy, res["height"] / 2)) < 1e-9, (aspect, delta, res)
            assert in_bounds(res)

    # Free mode: a small wide box stays wide (not turned into a tall box), grows to the largest fit,
    # and keeps its aspect through four quarter turns
    small = {"x": 0.4, "y": 0.4, "width": 0.2, "height": 0.1}
    res = rotate(small, 90, 4000, 2000, 0)
    assert abs(pix_aspect(res, 2000, 4000) - pix_aspect(small, 4000, 2000)) < 1e-9
    assert fills(res), res
    cur, iw_, ih_ = small, 4000, 2000
    for _ in range(4):
        cur = rotate(cur, 90, iw_, ih_, 0)
        iw_, ih_ = ih_, iw_
        assert fills(cur) and in_bounds(cur), cur
    assert abs(pix_aspect(cur, 4000, 2000) - pix_aspect(small, 4000, 2000)) < 1e-9, cur

    # Too large for the rotated image: shrinks keeping the aspect, shifted into bounds
    for aspect in (0, 16 / 9):
        res = rotate({"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0}, 90, 4000, 2000, aspect)
        want = 16 / 9 if aspect else 2.0
        assert abs(pix_aspect(res, 2000, 4000) - want) < 1e-9, (aspect, res)
        assert in_bounds(res)
        assert abs(res["width"] - 1.0) < 1e-9, res  # limited by the full width, not smaller than needed
    # Near an edge: stays in bounds with the right aspect, only shifted as far as needed
    edge = {"x": 0.0, "y": 0.6, "width": 0.3, "height": 0.4}
    for aspect in (0, 16 / 9):
        res = rotate(edge, 90, 4000, 2000, aspect)
        assert in_bounds(res)
        want = 16 / 9 if aspect else pix_aspect(edge, 4000, 2000)
        assert abs(pix_aspect(res, 2000, 4000) - want) < 1e-9, (aspect, res)
        assert fills(res), res
    print("[✓] rotateCrop: aspect kept, fits to width around the projected centre, in bounds, 180 exact")

    # cropToRaw must agree with the Python export mapping: exporting (flip, rotate, then crop displayed
    # rect) must equal cropping the raw image at cropToRaw() and then flipping and rotating that region.
    w, h = 40, 20
    raw = Image.new("RGB", (w, h))
    for x in range(w):
        for y in range(h):
            raw.putpixel((x, y), (x * 6, y * 12, (x + y) % 256))
    src = tempfile.mktemp(suffix=".png")
    raw.save(src)
    transposes = {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}
    try:
        for rot, fh, fv in [(r, a, b) for r in (0, 90, 180, 270) for a in (False, True) for b in (False, True)]:
            for c in ({"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0},
                      {"x": 0.25, "y": 0.5, "width": 0.5, "height": 0.25},
                      {"x": 0.5, "y": 0.0, "width": 0.25, "height": 0.75}):
                out = export_cropped_image(src, c["x"], c["y"], c["width"], c["height"], rotation=rot, flip_h=fh, flip_v=fv)
                try:
                    with Image.open(out) as exported:
                        exported = exported.convert("RGB")
                        m = to_raw(c, rot, fh, fv)
                        box = (round(m["x"] * w), round(m["y"] * h),
                               round((m["x"] + m["width"]) * w), round((m["y"] + m["height"]) * h))
                        region = raw.crop(box)
                        if fh:
                            region = region.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
                        if fv:
                            region = region.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
                        if rot:
                            region = region.transpose(transposes[rot])
                        assert exported.size == region.size, f"rot {rot} {c}: {exported.size} != {region.size}"
                        assert exported.mode == region.mode and exported.tobytes() == region.tobytes(), f"rot {rot} flip {fh},{fv} {c}: pixel mismatch"
                finally:
                    os.remove(out)

        # The flip buttons mirror the image as displayed, also when it is on its side
        def displayed(rot, fh, fv):
            out = export_cropped_image(src, rotation=rot, flip_h=fh, flip_v=fv)
            try:
                with Image.open(out) as im:
                    return im.convert("RGB")
            finally:
                os.remove(out)
        mirrors = {True: Image.Transpose.FLIP_LEFT_RIGHT, False: Image.Transpose.FLIP_TOP_BOTTOM}
        for rot, fh, fv in [(r, a, b) for r in (0, 90, 180, 270) for a in (False, True) for b in (False, True)]:
            for horizontally, mirror in mirrors.items():
                f = json.loads(probe.toggle(fh, fv, rot, horizontally))
                assert displayed(rot, f["horizontal"], f["vertical"]).tobytes() == displayed(rot, fh, fv).transpose(mirror).tobytes(), \
                    f"rot {rot} flip {fh},{fv}: wrong axis for horizontally={horizontally}"
    finally:
        os.remove(src)
    assert close(json.loads(probe.flip(json.dumps(crop), True, False)), {"x": 0.4, "y": 0.2, "width": 0.5, "height": 0.3})
    assert close(json.loads(probe.flip(json.dumps(crop), False, True)), {"x": 0.1, "y": 0.5, "width": 0.5, "height": 0.3})
    print("[✓] cropToRaw matches the Python export mapping for all rotations and flips")
    print("[✓] toggleFlip mirrors the displayed image at every rotation")

def check_no_negative_crops(engine):
    """Flipping or rotating a box at the image's far edge never gives a position below 0."""
    component = QQmlComponent(engine)
    component.setData(b"""import QtQuick
import "rotation.js" as Rot
Item {
    function lowest() {
        let low = 0;
        for (let i = 1; i < 4000; i++) {
            const w = 0.2 + 0.8 * i / 4000, h = w * 3024 / 4032 * 9 / 21;
            const c = { x: 1 - w, y: 1 - h, width: w, height: h };
            for (const r of [Rot.flipCrop(c, true, true), Rot.projectCrop(c, 90), Rot.projectCrop(c, 180), Rot.projectCrop(c, 270)])
                low = Math.min(low, r.x, r.y);
        }
        return low;
    }
}""", QUrl.fromLocalFile(os.path.abspath("contents/ui/negative-test.qml")))
    item = component.create()
    assert item is not None, [e.toString() for e in component.errors()]
    assert item.lowest() == 0, item.lowest()
    print("[✓] Flips and rotations never give a negative crop position")

def check_flip_image(obj):
    """flipImage() on config.qml / CropDialogWindow.qml: crop follows the image, axes swap on quarter turns."""
    keys = ("cfg_CropX", "cfg_CropY", "cfg_CropWidth", "cfg_CropHeight")
    def state():
        return [obj.property(k) for k in keys], obj.property("cfg_FlipHorizontal"), obj.property("cfg_FlipVertical")
    def expect(crop, fh, fv):
        c, h, v = state()
        assert all(abs(a - b) < 1e-9 for a, b in zip(c, crop)) and (h, v) == (fh, fv), (state(), crop, fh, fv)
    saved = [obj.property(k) for k in keys + ("cfg_Rotation",)]
    for k, v in zip(keys + ("cfg_Rotation",), (0.1, 0.2, 0.3, 0.4, 0)):
        obj.setProperty(k, v)
    expect((0.1, 0.2, 0.3, 0.4), False, False)
    obj.flipImage(True)
    expect((0.6, 0.2, 0.3, 0.4), True, False)
    obj.flipImage(False)
    expect((0.6, 0.4, 0.3, 0.4), True, True)
    obj.flipImage(True)
    obj.flipImage(False)
    expect((0.1, 0.2, 0.3, 0.4), False, False)
    obj.setProperty("cfg_Rotation", 90)
    obj.flipImage(True)
    expect((0.6, 0.2, 0.3, 0.4), False, True)
    obj.flipImage(True)
    expect((0.1, 0.2, 0.3, 0.4), False, False)
    for k, v in zip(keys + ("cfg_Rotation",), saved):
        obj.setProperty(k, v)

def test_dialog_rotation(engine):
    from PyQt6.QtCore import QEventLoop
    print("\n--- Running rotation tests on CropDialogWindow.qml ---")
    component = QQmlComponent(engine, QUrl.fromLocalFile(os.path.abspath("contents/ui/CropDialogWindow.qml")))
    dlg = component.createWithInitialProperties({"cfg_Image": "file:///tmp/wallpaper_sample_16_9.png"})
    assert dlg is not None, [e.toString() for e in component.errors()]
    loop = QEventLoop()
    QTimer.singleShot(400, loop.quit)
    loop.exec()

    def crop():
        return [dlg.property(k) for k in ("cfg_CropX", "cfg_CropY", "cfg_CropWidth", "cfg_CropHeight")]

    def close(a, b):
        return all(abs(x - y) < 1e-9 for x, y in zip(a, b))

    # Locked 4:3 ratio, selection away from the centre: the box keeps its ratio, fits to the rotated
    # image's width, follows the projected centre vertically, and nothing changes it afterwards
    dlg.setProperty("cfg_AspectRatioMode", 5)
    x, y, w, h = 0.1, 0.2, 0.3, 0.3 * 3840 / 2160 * 3 / 4
    for k, v in zip(("cfg_CropX", "cfg_CropY", "cfg_CropWidth", "cfg_CropHeight"), (x, y, w, h)):
        dlg.setProperty(k, v)
    assert dlg.property("cfg_Rotation") == 0
    size0 = dlg.property("rotatedImageSize").toVariant()
    assert (size0["width"], size0["height"]) == (3840, 2160), size0

    dlg.rotateImage(90)
    assert dlg.property("cfg_Rotation") == 90
    size90 = dlg.property("rotatedImageSize").toVariant()
    assert (size90["width"], size90["height"]) == (2160, 3840), size90
    after = crop()
    assert abs(after[2] * 2160 / (after[3] * 3840) - 4 / 3) < 1e-9, after
    assert abs(after[2] - 1.0) < 1e-9 and abs(after[0]) < 1e-9, after  # full width
    assert abs((after[1] + after[3] / 2) - (x + w / 2)) < 1e-9, after  # projected centre (vertical)
    assert dlg.property("cfg_AspectRatioMode") == 5
    QTimer.singleShot(200, loop.quit)
    loop.exec()
    assert close(crop(), after), f"selection changed after rotating: {crop()} vs {after}"

    # 180 degrees is exact; free mode keeps the box's own aspect
    dlg.setProperty("cfg_AspectRatioMode", 1)
    dlg.rotateImage(90)  # now 180 total
    assert dlg.property("cfg_Rotation") == 180
    before = crop()
    dlg.rotateImage(-90)
    assert dlg.property("cfg_Rotation") == 90
    assert abs(crop()[2] * 2160 / (crop()[3] * 3840) - before[2] * 3840 / (before[3] * 2160)) < 1e-9
    for _ in range(3):
        dlg.rotateImage(90)
    assert dlg.property("cfg_Rotation") == 0
    check_flip_image(dlg)
    print("[✓] Dialog flipImage mirrors the displayed image and its crop box")
    print("[✓] Dialog rotateImage keeps the ratio, fits to width around the projected centre, and nothing changes it afterwards")

def load_crop_window(engine, qml, crop, mode):
    """Shows config.qml or CropDialogWindow.qml in a window with a 3840x2160 image and the given crop."""
    from PyQt6.QtCore import QEventLoop
    from PyQt6.QtQuick import QQuickWindow
    component = QQmlComponent(engine, QUrl.fromLocalFile(os.path.abspath(f"contents/ui/{qml}")))
    page = component.createWithInitialProperties(dict(
        zip(("cfg_CropX", "cfg_CropY", "cfg_CropWidth", "cfg_CropHeight"), crop),
        cfg_Image="file:///tmp/wallpaper_sample_16_9.png", cfg_AspectRatioMode=mode))
    assert page is not None, [e.toString() for e in component.errors()]
    win = QQuickWindow()
    win.resize(1100, 1000)
    page.setParentItem(win.contentItem())
    page.setWidth(1100)
    page.setHeight(1000)
    win.show()
    loop = QEventLoop()
    QTimer.singleShot(500, loop.quit)
    loop.exec()
    # Loading may enforce the ratio mode, so set the crop again
    for k, v in zip(("cfg_CropX", "cfg_CropY", "cfg_CropWidth", "cfg_CropHeight"), crop):
        page.setProperty(k, v)
    QTest.qWait(50)
    return win, page

def get_crop(page):
    return [page.property(k) for k in ("cfg_CropX", "cfg_CropY", "cfg_CropWidth", "cfg_CropHeight")]

def crop_point(page, fx, fy):
    """Window position of a point of the crop box; (0, 0) is its top left and (1, 1) its bottom right."""
    from PyQt6.QtCore import QObject, QPointF
    view = page.findChild(QObject, "cropViewport")
    p = QPointF(view.property("boxX") + fx * view.property("boxW"), view.property("boxY") + fy * view.property("boxH"))
    return view.mapToScene(p)

def test_wheel(engine):
    from PyQt6.QtCore import QPoint, Qt
    from PyQt6.QtGui import QWheelEvent
    print("\n--- Running canvas wheel tests ---")
    for qml in ("config.qml", "CropDialogWindow.qml"):
        win, page = load_crop_window(engine, qml, (0.2, 0.2, 0.5, 0.5), 1)
        # The page around the canvas scrolls itself; doing it from the canvas made it scroll at another speed
        scroller = QQmlComponent(engine)
        scroller.setData(b"import QtQuick; Item { property real contentY: 500; property real contentHeight: 5000 }", QUrl())
        holder = scroller.create()
        holder.setParentItem(win.contentItem())
        page.setParentItem(holder)
        QTest.qWait(50)
        for modifier in (Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ControlModifier):
            p = crop_point(page, 0.25, 0.75)
            event = QWheelEvent(p, p, QPoint(), QPoint(0, 120), Qt.MouseButton.NoButton, modifier,
                                Qt.ScrollPhase.NoScrollPhase, False)
            QApplication.sendEvent(win, event)
            assert not event.isAccepted(), f"{qml}: the canvas kept a wheel event from the page"
            assert get_crop(page) == [0.2, 0.2, 0.5, 0.5], f"{qml}: the wheel changed the crop"
            assert holder.property("contentY") == 500, f"{qml}: the canvas scrolled the page by itself"
        page.setParentItem(win.contentItem())
        win.close()
        print(f"[✓] {qml}: the canvas leaves the mouse wheel to the page")

def test_resize(engine):
    from PyQt6.QtCore import QObject, QPoint, QPointF, Qt
    print("\n--- Running crop box resize tests ---")
    ctrl, none = Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.NoModifier
    zones = {"TL": (0, 0), "T": (.5, 0), "TR": (1, 0), "R": (1, .5), "BR": (1, 1), "B": (.5, 1), "BL": (0, 1), "L": (0, .5)}
    start = (0.3, 0.3, 0.4, 0.4)  # centred, 16:9 in a 16:9 image
    for qml in ("config.qml", "CropDialogWindow.qml"):
        win, page = load_crop_window(engine, qml, start, 1)
        view = page.findChild(QObject, "cropViewport")

        def drag(zone, dx, dy, modifiers, crop=start, mode=1):
            """Drags a zone by a fraction of the displayed image with real mouse events."""
            page.setProperty("cfg_AspectRatioMode", mode)
            QTest.qWait(5)
            for k, v in zip(("cfg_CropX", "cfg_CropY", "cfg_CropWidth", "cfg_CropHeight"), crop):
                page.setProperty(k, v)
            a = crop_point(page, *zones[zone]).toPoint()
            b = a + QPoint(round(dx * view.property("dispW")), round(dy * view.property("dispH")))
            QTest.mousePress(win, Qt.MouseButton.LeftButton, modifiers[0], a)
            for m in modifiers:
                move(win, b, m)
            QTest.mouseRelease(win, Qt.MouseButton.LeftButton, modifiers[-1], b)
            return get_crop(page)

        def move(win, pos, modifiers):
            from PyQt6.QtGui import QMouseEvent
            from PyQt6.QtCore import QEvent
            p = QPointF(pos)
            QApplication.sendEvent(win, QMouseEvent(QEvent.Type.MouseMove, p, p, Qt.MouseButton.NoButton,
                                                    Qt.MouseButton.LeftButton, modifiers))

        def near(got, want, what, tol=0.003):
            assert all(abs(g - w) < tol for g, w in zip(got, want)), f"{qml} {what}: got {got}, expected {want}"

        for zone, (fx, fy) in zones.items():
            sx, sy = round(fx * 2 - 1), round(fy * 2 - 1)
            for mods in ([none], [ctrl]):
                k = 2 if mods[0] == ctrl else 1
                # Free: only the dragged sides move, or with Ctrl also the opposite ones
                w, h = 0.4 + 0.1 * k * abs(sx), 0.4 + 0.1 * k * abs(sy)
                x = 0.5 - w / 2 if k == 2 or sx == 0 else (0.3 if sx > 0 else 0.7 - w)
                y = 0.5 - h / 2 if k == 2 or sy == 0 else (0.3 if sy > 0 else 0.7 - h)
                near(drag(zone, 0.1 * sx, 0.1 * sy, mods), (x, y, w, h), f"free {zone} ctrl={k == 2}")
                # Locked: both dimensions grow; an edge keeps the box centred along that edge
                s = 0.4 + 0.1 * k
                x = 0.5 - s / 2 if k == 2 or sx == 0 else (0.3 if sx > 0 else 0.7 - s)
                y = 0.5 - s / 2 if k == 2 or sy == 0 else (0.3 if sy > 0 else 0.7 - s)
                near(drag(zone, 0.1 * sx, 0.1 * sy, mods, mode=2), (x, y, s, s), f"locked {zone} ctrl={k == 2}")

        # Ctrl can be pressed or released during a drag
        near(drag("R", 0.1, 0, [none, ctrl]), (0.2, 0.3, 0.6, 0.4), "Ctrl pressed mid-drag")
        near(drag("R", 0.1, 0, [ctrl, none]), (0.3, 0.3, 0.5, 0.4), "Ctrl released mid-drag")
        # A locked corner follows vertical movement too
        assert drag("BR", 0, 0.1, [none], mode=2)[2] > 0.41, f"{qml}: locked corner ignored vertical movement"
        # Growing stops where the first side meets the image border, without moving the centre
        off = (0.1, 0.3, 0.4, 0.4)
        near(drag("R", 0.45, 0, [ctrl], off), (0, 0.3, 0.6, 0.4), "Ctrl at the border")
        near(drag("R", 0.45, 0, [ctrl], off, 2), (0, 0.2, 0.6, 0.6), "locked Ctrl at the border")
        # Shrinking to the minimum keeps the locked ratio and the box inside the image
        for zone, (fx, fy) in zones.items():
            for mods in ([none], [ctrl]):
                x, y, w, h = drag(zone, 0.6 * (1 - 2 * fx), 0.6 * (1 - 2 * fy), mods, mode=2)
                assert w > 0 and abs(w - h) < 1e-9, f"{qml}: minimum {zone} lost the ratio: {w}, {h}"
                assert x >= 0 and y >= 0 and x + w <= 1 + 1e-9 and y + h <= 1 + 1e-9
        # The whole edge can be dragged, not just its handle; the middle still moves the box
        zones["R2"] = (1, 0.3)
        near(drag("R2", 0.1, 0, [none]), (0.3, 0.3, 0.5, 0.4), "edge away from its handle")
        zones["M"] = (0.5, 0.5)
        near(drag("M", 0.1, 0.1, [none]), (0.4, 0.4, 0.4, 0.4), "move")
        near(drag("M", 0.1, 0.1, [none], (0.45, 0.45, 0.04, 0.04)), (0.55, 0.55, 0.04, 0.04), "move a small box")
        del zones["R2"], zones["M"]
        win.close()
        print(f"[✓] {qml}: eight handles, locked ratio, Ctrl from the centre, borders and minimum size")

def test_reset_image(engine):
    from PyQt6.QtCore import QObject, QPointF, Qt
    print("\n--- Running rotation and flip reset tests ---")
    start = (0.1, 0.2, 0.3, 0.4)
    def orientation(page):
        return [page.property(k) for k in ("cfg_Rotation", "cfg_FlipHorizontal", "cfg_FlipVertical")]
    for qml in ("config.qml", "CropDialogWindow.qml"):
        win, page = load_crop_window(engine, qml, start, 1)
        button = page.findChild(QObject, "resetImageButton")
        assert not button.property("enabled"), f"{qml}: reset enabled with nothing to reset"
        for rotation in (0, 90, 180, 270):
            for h in (False, True):
                for v in (False, True):
                    for k, val in zip(("cfg_CropX", "cfg_CropY", "cfg_CropWidth", "cfg_CropHeight"), start):
                        page.setProperty(k, val)
                    if h: page.flipImage(True)
                    if v: page.flipImage(False)
                    if rotation: page.rotateImage(rotation)
                    assert button.property("enabled") == (rotation != 0 or h or v), (qml, rotation, h, v)
                    if button.property("enabled"):
                        p = button.mapToScene(QPointF(button.width() / 2, button.height() / 2)).toPoint()
                        QTest.mouseClick(win, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier, p)
                    assert orientation(page) == [0, False, False], (qml, rotation, h, v, orientation(page))
                    assert page.property("cfg_AspectRatioMode") == 1
                    got = get_crop(page)
                    if rotation in (0, 180):  # quarter turns refit the box, see rotateCrop()
                        assert all(abs(a - b) < 1e-9 for a, b in zip(got, start)), (qml, rotation, h, v, got)
                    else:
                        assert abs(got[2] / got[3] - 0.75) < 1e-9, (qml, rotation, h, v, got)
                        assert got[0] >= 0 and got[1] >= 0 and got[0] + got[2] <= 1 + 1e-9 and got[1] + got[3] <= 1 + 1e-9
                    assert not button.property("enabled")
        win.close()
        print(f"[✓] {qml}: one click undoes all 16 rotation and flip combinations")

def test_dialog_fits(engine):
    """No control of the crop window is cut off, at its minimum width and on smaller screens."""
    print("\n--- Running crop window width tests ---")
    app = QApplication.instance()
    normal = app.font()
    def right_edges(item):
        for c in item.childItems():
            if c.isVisible() and c.width() > 0:
                if c.metaObject().className().startswith(("QQuickButton", "Button", "QQuickCheckBox", "CheckBox", "ToolButton", "QQuickToolButton")):
                    yield c.mapToScene(QPointF(c.width(), 0)).x(), c.property("text")
                yield from right_edges(c)
    from PyQt6.QtCore import QPointF
    try:
        for size in (10, 13):
            font = app.font()
            font.setPointSize(size)
            app.setFont(font)
            fresh = QQmlApplicationEngine()  # picks up the font
            win, page = load_crop_window(fresh, "CropDialogWindow.qml", (0.2, 0.2, 0.5, 0.5), 0)
            needed = page.property("minimumContentWidth")
            assert needed > 300, needed
            for width, error in ((max(850, needed), ""), (needed, "A long error message " * 6), (needed - 60, "")):
                page.setProperty("statusErrorMessage", error)
                win.resize(int(width + 0.999), 900)
                page.setWidth(int(width + 0.999))
                QTest.qWait(80)
                edges = list(right_edges(page))
                assert len(edges) >= 8, edges
                right, text = max(edges, key=lambda e: e[0])
                assert right <= page.width(), f"font {size}, width {width}: '{text}' ends at {right}"
            win.close()
    finally:
        app.setFont(normal)
    print("[✓] All crop window controls fit at the minimum width, with errors, and on smaller screens")

def test_shell_quoting(engine):
    """File names never reach the shell as code."""
    import shutil, subprocess
    print("\n--- Running shell quoting tests ---")
    marker = test_env.TEST_HOME + ".injected"
    names = ["$(touch$IFS$HOME'.injected').png", "`touch$IFS$HOME.injected`.png", "a'; touch $HOME.injected; '.png",
             'a"; touch $HOME.injected; ".png', "cost$100 $HOME \\ & | > *.png"]
    for name in names:
        path = os.path.join(test_env.TEST_HOME, name)
        shutil.copyfile("/tmp/wallpaper_sample_16_9.png", path)
        for url in ("file://" + path, QUrl.fromLocalFile(path).toString()):
            component = QQmlComponent(engine, QUrl.fromLocalFile(os.path.abspath("contents/ui/config.qml")))
            page = component.createWithInitialProperties({"cfg_Image": url, "cfg_ShowContextMenu": False})
            assert page is not None, [e.toString() for e in component.errors()]
            command = page.backendCommand(["--get-info", url])
            command = command.toVariant() if hasattr(command, "toVariant") else command
            args = subprocess.run(["sh", "-c", command.replace("'python3'", "printf '%s\\n'", 1)], capture_output=True, text=True)
            assert args.stdout.splitlines()[1:] == ["--get-info", url], (url, args.stdout)
            page.queryImageMetadata(url)
            page.convertImageToSrgb()
            QTest.qWait(500)
            assert not os.path.exists(marker), f"a file name was run as a command: {name}"
            page.deleteLater()
    print("[✓] File names with shell characters are passed on unchanged and never run")

def test_dialog_login_checkbox(engine):
    from PyQt6.QtCore import QObject, pyqtProperty
    from PyQt6.QtQml import QQmlContext
    print("\n--- Running login checkbox tests on CropDialogWindow.qml ---")

    def make_stub(backend, manager, hint=""):
        class Stub(QObject):
            @pyqtProperty(str, constant=True)
            def loginBackend(self): return backend
            @pyqtProperty(str, constant=True)
            def loginManagerName(self): return manager
            @pyqtProperty(str, constant=True)
            def loginHint(self): return hint
        return Stub()

    url = QUrl.fromLocalFile(os.path.abspath("contents/ui/CropDialogWindow.qml"))
    cases = [
        # The label never names the backend; only an unsupported manager is named, in the tooltip
        (None, "Login Screen", True, None),  # no bridge: enabled as before
        (make_stub("sddm", "sddm"), "Login Screen", True, None),
        (make_stub("plasmalogin", "plasmalogin"), "Login Screen", True, None),
        (make_stub("", "gdm"), "Login Screen", False, "Login screen wallpaper is not supported for gdm"),
        (make_stub("", "sddm", "Choose a theme"), "Login Screen", False, "Choose a theme"),
        (make_stub("", ""), "Login Screen", False, "No supported login manager found"),
    ]
    for stub, text, enabled, tip in cases:
        ctx = QQmlContext(engine.rootContext())
        if stub is not None:
            ctx.setContextProperty("wallpaperBridge", stub)
        component = QQmlComponent(engine, url)
        # No cfg_Image, so the bridge-only image calls are not exercised
        dlg = component.create(ctx)
        assert dlg is not None, [e.toString() for e in component.errors()]
        cb = dlg.findChild(QObject, "loginCheckbox")
        assert cb is not None
        assert cb.property("text") == text, cb.property("text")
        assert cb.property("enabled") is enabled, (text, cb.property("enabled"))
        if tip is not None:
            assert cb.property("unsupportedTip") == tip, cb.property("unsupportedTip")
        if stub is not None:  # the bridge goes away first when the window closes
            from PyQt6.QtCore import qInstallMessageHandler
            messages = []
            previous = qInstallMessageHandler(lambda kind, context, text: messages.append(text))
            ctx.setContextProperty("wallpaperBridge", None)
            qInstallMessageHandler(previous)
            assert not any("TypeError" in m for m in messages), messages
        dlg.deleteLater()
    print("[✓] Login checkbox label/enabled follow the bridge")

def test_config_logic():
    app = QApplication(sys.argv)
    create_dummy_images()
    engine = QQmlApplicationEngine()

    url = QUrl.fromLocalFile(os.path.abspath("contents/ui/config.qml"))
    component = QQmlComponent(engine, url)
    if component.isError():
        for err in component.errors():
            print(f"[!] Error: {err.toString()}")
        return False

    obj = component.create()
    if not obj:
        print("[!] Failed to create config object")
        return False

    print("\n--- Running Functional Logic Tests on config.qml ---")
    # Test setting image
    obj.setProperty("cfg_Image", "file:///tmp/wallpaper_sample_16_9.png")
    print(f"[✓] Set cfg_Image: {obj.property('cfg_Image')}")

    # Test initial crop properties
    print(f"[✓] Default Crop: X={obj.property('cfg_CropX')}, Y={obj.property('cfg_CropY')}, W={obj.property('cfg_CropWidth')}, H={obj.property('cfg_CropHeight')}")

    # Invoke fitToScreenCrop
    obj.fitToScreenCrop(False)
    print(f"[✓] After fitToScreenCrop(False): X={obj.property('cfg_CropX')}, Y={obj.property('cfg_CropY')}, W={obj.property('cfg_CropWidth')}, H={obj.property('cfg_CropHeight')}")

    # Invoke centerCurrentCrop
    obj.centerCurrentCrop()
    print(f"[✓] After centerCurrentCrop: X={obj.property('cfg_CropX')}, Y={obj.property('cfg_CropY')}")

    # Invoke resetCrop
    obj.resetCrop()
    print(f"[✓] After resetCrop: X={obj.property('cfg_CropX')}, Y={obj.property('cfg_CropY')}, W={obj.property('cfg_CropWidth')}, H={obj.property('cfg_CropHeight')}")
    assert obj.property('cfg_CropWidth') == 1.0
    assert obj.property('cfg_CropHeight') == 1.0

    # Test formatDisplayPath and toEncodedFileUrl
    encoded_sample = "file:///tmp/Sample%20%5Btag%5D%20%28artist%29%20%2308%20original.png"
    decoded_display = obj.formatDisplayPath(encoded_sample)
    assert decoded_display == "/tmp/Sample [tag] (artist) #08 original.png", f"Unexpected display path: {decoded_display}"
    re_encoded = obj.toEncodedFileUrl(decoded_display)
    assert QUrl(re_encoded).toLocalFile() == decoded_display
    print(f"[✓] Display path decoding & re-encoding passed: {decoded_display}")

    # Test that opening settings with existing config does not mutate any cfg_* properties (no false unsaved changes)
    from PyQt6.QtCore import QEventLoop, QTimer
    from PyQt6.QtGui import QImage
    test_img_path = "/tmp/test_wallpaper_unsaved_check.png"
    img = QImage(800, 1000, QImage.Format.Format_RGB32)
    img.fill(0x224466)
    img.save(test_img_path)

    initial_props = {
        "cfg_Image": f"file://{test_img_path}",
        "cfg_CropX": 0.1,
        "cfg_CropY": 0.2,
        "cfg_CropWidth": 0.8,
        "cfg_CropHeight": 0.6,
        "cfg_AspectRatioMode": 0,
        "cfg_Rotation": 90,
        "cfg_FlipHorizontal": True,
        "cfg_FlipVertical": True,
        "cfg_ShowContextMenu": True,
    }
    loaded_obj = component.createWithInitialProperties(initial_props)
    assert loaded_obj is not None, "Failed to create config.qml with initial properties"
    loop = QEventLoop()
    QTimer.singleShot(250, loop.quit)
    loop.exec()
    for k, expected in initial_props.items():
        actual = loaded_obj.property(k)
        if isinstance(expected, float):
            assert abs(actual - expected) < 1e-9, f"{k} mutated on load: {expected} -> {actual}"
        else:
            assert actual == expected, f"{k} mutated on load: {expected} -> {actual}"
    os.remove(test_img_path)
    print("[✓] Initial config load preserves all cfg_* properties without false unsaved changes")

    # Rotate buttons: in a locked-ratio mode the selection keeps its ratio, fits to the rotated
    # image's width around the projected centre, and nothing changes it afterwards
    rot_obj = component.createWithInitialProperties({"cfg_Image": "file:///tmp/wallpaper_sample_16_9.png"})
    assert rot_obj is not None
    loop = QEventLoop()
    QTimer.singleShot(400, loop.quit)
    loop.exec()
    rot_obj.setProperty("cfg_AspectRatioMode", 5)
    rx, ry, rw, rh = 0.1, 0.2, 0.3, 0.3 * 3840 / 2160 * 3 / 4  # 4:3 box in image pixels
    for k, v in zip(("cfg_CropX", "cfg_CropY", "cfg_CropWidth", "cfg_CropHeight"), (rx, ry, rw, rh)):
        rot_obj.setProperty(k, v)
    def rcrop():
        return [rot_obj.property(k) for k in ("cfg_CropX", "cfg_CropY", "cfg_CropWidth", "cfg_CropHeight")]
    rot_obj.rotateImage(90)
    assert rot_obj.property("cfg_Rotation") == 90
    after = rcrop()
    assert abs(after[2] * 2160 / (after[3] * 3840) - 4 / 3) < 1e-9, after
    assert abs(after[2] - 1.0) < 1e-9 and abs(after[0]) < 1e-9, after  # full width
    assert abs((after[1] + after[3] / 2) - (rx + rw / 2)) < 1e-9, after  # projected centre (vertical)
    QTimer.singleShot(200, loop.quit)
    loop.exec()
    assert all(abs(p - q) < 1e-9 for p, q in zip(rcrop(), after)), f"selection changed after rotating: {rcrop()}"
    assert rot_obj.property("cfg_AspectRatioMode") == 5
    # Free mode keeps the box's own aspect; four quarter turns return to rotation 0
    rot_obj.setProperty("cfg_AspectRatioMode", 1)
    rot_obj.rotateImage(-90)
    assert rot_obj.property("cfg_Rotation") == 0
    for _ in range(4):
        rot_obj.rotateImage(-90)
    assert rot_obj.property("cfg_Rotation") == 0
    check_flip_image(rot_obj)
    print("[✓] Settings flipImage mirrors the displayed image and its crop box")
    print("[✓] Settings rotateImage keeps the ratio, fits to width around the projected centre, and nothing changes it afterwards")

    # Test window-proportional canvasHeight scaling
    from PyQt6.QtQuick import QQuickWindow, QQuickItem
    detached_h = obj.property("canvasHeight")
    assert detached_h >= 468.0, f"Expected minHeight >= 468, got {detached_h}"
    assert obj.property("windowHeight") == 0.0

    test_win = QQuickWindow()
    test_win.setWidth(1024)
    test_win.setHeight(768)
    obj.setParentItem(test_win.contentItem())
    assert obj.property("windowHeight") == 768.0
    assert obj.property("canvasHeight") == 576.0, f"Expected 576.0 (75% of 768), got {obj.property('canvasHeight')}"

    test_win.setHeight(1080)
    assert obj.property("windowHeight") == 1080.0
    assert obj.property("canvasHeight") == 810.0, f"Expected 810.0 (75% of 1080), got {obj.property('canvasHeight')}"
    print("[✓] Responsive canvasHeight scales dynamically with window size")

    test_rotation_logic(engine)
    check_no_negative_crops(engine)
    test_dialog_rotation(engine)
    test_dialog_login_checkbox(engine)
    test_wheel(engine)
    test_resize(engine)
    test_reset_image(engine)
    test_dialog_fits(engine)
    test_shell_quoting(engine)

    print("[SUCCESS] All functional logic tests passed!")
    return True

if __name__ == "__main__":
    if test_config_logic():
        sys.exit(0)
    else:
        sys.exit(1)
