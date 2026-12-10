#!/usr/bin/env python3
"""
Interactive / functional unit test for the interactive crop math logic
and property updates in config.qml.
"""

import sys
import os
from PyQt6.QtWidgets import QApplication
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
    function toRaw(crop, rot) { return JSON.stringify(Rot.cropToRaw(JSON.parse(crop), rot)); }
    function size(iw, ih, rot) { return JSON.stringify(Rot.rotatedSize(iw, ih, rot)); }
    function rotate(crop, delta, iw, ih, aspect) { return JSON.stringify(Rot.rotateCrop(JSON.parse(crop), delta, iw, ih, aspect)); }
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

    def to_raw(crop, rot):
        return json.loads(probe.toRaw(json.dumps(crop), rot))

    def close(a, b):
        return all(abs(a[k] - b[k]) < 1e-9 for k in ("x", "y", "width", "height"))

    # normalization and rotated size
    assert [probe.norm(v) for v in (0, 90, 180, 270, 360, -90, 450, 44, 46)] == [0, 90, 180, 270, 0, 270, 90, 0, 90]
    assert json.loads(probe.size(400, 200, 0)) == {"width": 400, "height": 200}
    assert json.loads(probe.size(400, 200, 90)) == {"width": 200, "height": 400}
    assert json.loads(probe.size(400, 200, 180)) == {"width": 400, "height": 200}
    assert json.loads(probe.size(400, 200, 270)) == {"width": 200, "height": 400}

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

    def pix_area(c, iw, ih):
        return c["width"] * iw * c["height"] * ih

    # 180 degrees is the exact projection in every mode
    for aspect in (0, 16 / 9):
        assert close(rotate(crop, 180, 4000, 2000, aspect), project(crop, 180))

    # Quarter turns, free (aspect 0) and locked: centre projected, aspect and area kept when it fits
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
            assert abs(cx - pcx) < 1e-9 and abs(cy - pcy) < 1e-9, (aspect, delta, res)
            assert abs(pix_area(res, ih0, iw0) - pix_area(wide, iw0, ih0)) < 1e-6, (aspect, delta, res)
            assert in_bounds(res)

    # Free mode: a small centred box that fits comes back unchanged after 4 quarter turns
    small = {"x": 0.4, "y": 0.4, "width": 0.2, "height": 0.1}
    cur, iw_, ih_ = small, 4000, 2000
    for _ in range(4):
        cur = rotate(cur, 90, iw_, ih_, 0)
        iw_, ih_ = ih_, iw_
    assert close(cur, small), cur
    # a wide box stays wide in free mode (not turned into a tall box)
    res = rotate(small, 90, 4000, 2000, 0)
    assert abs(pix_aspect(res, 2000, 4000) - pix_aspect(small, 4000, 2000)) < 1e-9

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
    print("[✓] rotateCrop: centre/aspect/area kept, bounds respected, 180 exact")

    # cropToRaw must agree with the Python export mapping: exporting (rotate, then crop displayed
    # rect) must equal cropping the raw image at cropToRaw() and then rotating that region.
    w, h = 40, 20
    raw = Image.new("RGB", (w, h))
    for x in range(w):
        for y in range(h):
            raw.putpixel((x, y), (x * 6, y * 12, (x + y) % 256))
    src = tempfile.mktemp(suffix=".png")
    raw.save(src)
    transposes = {90: Image.Transpose.ROTATE_270, 180: Image.Transpose.ROTATE_180, 270: Image.Transpose.ROTATE_90}
    try:
        for rot in (0, 90, 180, 270):
            rw, rh = (h, w) if rot in (90, 270) else (w, h)
            for c in ({"x": 0.0, "y": 0.0, "width": 1.0, "height": 1.0},
                      {"x": 0.25, "y": 0.5, "width": 0.5, "height": 0.25},
                      {"x": 0.5, "y": 0.0, "width": 0.25, "height": 0.75}):
                out = export_cropped_image(src, c["x"], c["y"], c["width"], c["height"], rotation=rot)
                try:
                    with Image.open(out) as exported:
                        exported = exported.convert("RGB")
                        m = to_raw(c, rot)
                        box = (round(m["x"] * w), round(m["y"] * h),
                               round((m["x"] + m["width"]) * w), round((m["y"] + m["height"]) * h))
                        region = raw.crop(box)
                        if rot:
                            region = region.transpose(transposes[rot])
                        assert exported.size == region.size, f"rot {rot} {c}: {exported.size} != {region.size}"
                        assert list(exported.getdata()) == list(region.getdata()), f"rot {rot} {c}: pixel mismatch"
                finally:
                    os.remove(out)
    finally:
        os.remove(src)
    print("[✓] cropToRaw matches the Python export mapping for all rotations")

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

    print("[SUCCESS] All functional logic tests passed!")
    return True

if __name__ == "__main__":
    if test_config_logic():
        sys.exit(0)
    else:
        sys.exit(1)
