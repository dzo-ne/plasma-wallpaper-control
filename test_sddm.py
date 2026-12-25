#!/usr/bin/env python3
"""
Unit and functional tests for SDDM export, multi-target wallpaper setting logic,
and safe URL/path conversions (handling special characters like '#', '?', spaces).
"""

import test_env  # first: keeps the tests away from your settings
import os
import shutil
import subprocess
import sys
import tempfile
from PIL import Image

# Import from bin/
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "bin"))
import set_wallpaper
from set_wallpaper import export_cropped_image, get_active_sddm_theme, to_file_url, from_file_url

def test_url_handling():
    print("[*] Testing to_file_url() and from_file_url() special character handling ...")
    from PyQt6.QtCore import QUrl

    test_paths = [
        "/tmp/Wallpapers/Collection/2026-08-25 -- Photo Sample #08 -- image.jpg",
        "/tmp/Sample-123 [tag] artwork_(artist) original.png",
        "/tmp/wallpaper sample with spaces #01.png",
        "/tmp/question?mark#hash.jpg",
        "/tmp/percentage %20 literal % test.png",
        "/tmp/壁紙/japanese_wallpaper #03.png",
        "/tmp/test+plus&amp.jpg",
    ]

    for p in test_paths:
        url = to_file_url(p)
        assert ("%23" in url) if ("#" in p) else True
        assert " " not in url
        # Verify Qt parses URL correctly without fragment truncation
        qurl = QUrl(url)
        assert qurl.toLocalFile() == p, f"QUrl.toLocalFile() mismatch: '{qurl.toLocalFile()}' != '{p}'"
        # Verify from_file_url roundtrip
        dec = from_file_url(url)
        assert dec == p, f"from_file_url() mismatch: '{dec}' != '{p}'"
        # Verify idempotence
        assert to_file_url(url) == url

    # Test raw paths and unencoded file:// URLs
    raw = "/tmp/foo #08.jpg"
    assert from_file_url(raw) == raw
    assert from_file_url("file:///tmp/foo #08.jpg") == raw

    # Test export_cropped_image and double-encoding prevention on file path with #, [], ()
    special_img_path = os.path.join(tempfile.gettempdir(), "Sample [tag] (artist) #08 -- crop.png")
    test_img = Image.new("RGB", (200, 200), color=(0, 0, 255))
    test_img.save(special_img_path)
    try:
        single_url = to_file_url(special_img_path)
        assert "%25" not in single_url
        # Stripped file:// prefix (still percent-encoded) must resolve back to physical file without double-encoding
        stripped_encoded = single_url[7:]
        assert from_file_url(stripped_encoded) == special_img_path
        assert to_file_url(stripped_encoded) == single_url
        # Double-encoded file:// URL must self-heal back to single_url
        from urllib.parse import quote
        double_url = "file://" + quote(stripped_encoded, safe="/:@&+$,~-_.!*'")
        assert from_file_url(double_url) == special_img_path
        assert to_file_url(double_url) == single_url

        # Pass as encoded file URL
        out = export_cropped_image(single_url, 0.0, 0.0, 1.0, 1.0)
        assert os.path.isfile(out)
        os.remove(out)
        # Pass as raw path
        out2 = export_cropped_image(special_img_path, 0.0, 0.0, 1.0, 1.0)
        assert os.path.isfile(out2)
        os.remove(out2)
        print("  [✓] URL encoding, double-encoding prevention, and special character export passed")
    finally:
        if os.path.isfile(special_img_path):
            os.remove(special_img_path)

def test_export_cropped_image():
    print("[*] Testing export_cropped_image() ...")
    # Create test image: 1000x500 (2:1 aspect)
    test_img = Image.new("RGB", (1000, 500), color=(255, 0, 0))
    # Fill quadrants with different colors
    for x in range(500, 1000):
        for y in range(0, 500):
            test_img.putpixel((x, y), (0, 255, 0))

    src_tmp = tempfile.mktemp(suffix=".png")
    test_img.save(src_tmp)

    try:
        # 1. Full frame crop (0, 0, 1, 1)
        out1 = export_cropped_image(src_tmp, 0.0, 0.0, 1.0, 1.0)
        with Image.open(out1) as img1:
            assert img1.size == (1000, 500), f"Expected (1000, 500), got {img1.size}"
        os.remove(out1)
        print("  [✓] Full frame crop passed")

        # 2. Right half crop (0.5, 0.0, 0.5, 1.0)
        out2 = export_cropped_image(src_tmp, 0.5, 0.0, 0.5, 1.0)
        with Image.open(out2) as img2:
            assert img2.size == (500, 500), f"Expected (500, 500), got {img2.size}"
            # Check color is green
            assert img2.getpixel((10, 10)) == (0, 255, 0)
        os.remove(out2)
        print("  [✓] Sub-rectangle crop and color passed")

        # 3. Clamping boundary checks
        out3 = export_cropped_image(src_tmp, -0.2, -0.2, 1.5, 1.5)
        with Image.open(out3) as img3:
            assert img3.size == (1000, 500), f"Expected (1000, 500), got {img3.size}"
        os.remove(out3)
        print("  [✓] Clamping boundary check passed")

    finally:
        if os.path.isfile(src_tmp):
            os.remove(src_tmp)

def test_export_rotation():
    print("[*] Testing export_cropped_image() rotation ...")
    RED, GREEN, BLUE, YELLOW = (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)
    # 40x20 image, one colour per quadrant: TL red, TR green, BL blue, BR yellow
    test_img = Image.new("RGB", (40, 20), color=RED)
    for x in range(40):
        for y in range(20):
            if x >= 20 and y < 10:
                test_img.putpixel((x, y), GREEN)
            elif x < 20 and y >= 10:
                test_img.putpixel((x, y), BLUE)
            elif x >= 20 and y >= 10:
                test_img.putpixel((x, y), YELLOW)
    src_tmp = tempfile.mktemp(suffix=".png")
    test_img.save(src_tmp)

    # rotation -> (expected size, TL, TR, BL, BR) of the exported image
    cases = {
        0: ((40, 20), RED, GREEN, BLUE, YELLOW),
        90: ((20, 40), BLUE, RED, YELLOW, GREEN),
        180: ((40, 20), YELLOW, BLUE, GREEN, RED),
        270: ((20, 40), GREEN, YELLOW, RED, BLUE),
    }
    try:
        for rot, (size, tl, tr, bl, br) in cases.items():
            out = export_cropped_image(src_tmp, rotation=rot)
            try:
                with Image.open(out) as im:
                    assert im.size == size, f"rot {rot}: expected {size}, got {im.size}"
                    w, h = im.size
                    assert im.getpixel((0, 0)) == tl, f"rot {rot}: TL {im.getpixel((0, 0))} != {tl}"
                    assert im.getpixel((w - 1, 0)) == tr, f"rot {rot}: TR {im.getpixel((w - 1, 0))} != {tr}"
                    assert im.getpixel((0, h - 1)) == bl, f"rot {rot}: BL {im.getpixel((0, h - 1))} != {bl}"
                    assert im.getpixel((w - 1, h - 1)) == br, f"rot {rot}: BR {im.getpixel((w - 1, h - 1))} != {br}"
            finally:
                os.remove(out)
            print(f"  [✓] rotation {rot}: size and corner colours passed")

        # Crop is relative to the rotated image: rotate 90 cw (20x40), take the top half
        out = export_cropped_image(src_tmp, 0.0, 0.0, 1.0, 0.5, rotation=90)
        try:
            with Image.open(out) as im:
                assert im.size == (20, 20), f"Expected (20, 20), got {im.size}"
                assert im.getpixel((0, 0)) == BLUE
                assert im.getpixel((19, 0)) == RED
                assert im.getpixel((0, 19)) == BLUE
                assert im.getpixel((19, 19)) == RED
        finally:
            os.remove(out)
        print("  [✓] crop applied after rotation passed")
    finally:
        if os.path.isfile(src_tmp):
            os.remove(src_tmp)

def test_find_qdbus():
    print("[*] Testing find_qdbus() Qt 6 executable lookup (qdbus6 upstream, qdbus-qt6 on Fedora) ...")
    original_which = set_wallpaper.shutil.which
    try:
        def fake(available):
            return lambda name, *a, **k: f"/usr/bin/{name}" if name in available else None
        set_wallpaper.shutil.which = fake({"qdbus-qt6"})
        assert set_wallpaper.find_qdbus() == "/usr/bin/qdbus-qt6"
        set_wallpaper.shutil.which = fake({"qdbus6", "qdbus-qt6"})
        assert set_wallpaper.find_qdbus() == "/usr/bin/qdbus6"
        set_wallpaper.shutil.which = fake({"qdbus"})  # unversioned qdbus may be Qt 5: never used
        assert set_wallpaper.find_qdbus() is None
        # Desktop apply reports failure instead of raising when no qdbus exists
        assert set_wallpaper.set_desktop_wallpaper("/tmp/x.png") is False
    finally:
        set_wallpaper.shutil.which = original_which
    print("  [✓] qdbus6 preferred, qdbus-qt6 fallback, no unversioned qdbus, clean failure when missing")

def test_is_sddm_available():
    print("[*] Testing is_sddm_available() ...")
    with tempfile.TemporaryDirectory() as d:
        assert set_wallpaper.is_sddm_available(os.path.join(d, "missing")) is False
        assert set_wallpaper.is_sddm_available(d) is False  # exists but has no theme
        open(os.path.join(d, "stray-file"), "w").close()
        assert set_wallpaper.is_sddm_available(d) is False  # files are not themes
        os.mkdir(os.path.join(d, "breeze"))
        assert set_wallpaper.is_sddm_available(d) is True
    print("  [✓] false without a themes dir or theme, true with one")

def test_detect_login_backend():
    print("[*] Testing detect_login_backend() ...")
    with tempfile.TemporaryDirectory() as d:
        themes = os.path.join(d, "themes")
        os.makedirs(os.path.join(themes, "breeze"))
        no_themes = os.path.join(d, "no-themes")
        unit = os.path.join(d, "display-manager.service")
        none = (os.path.join(d, "absent-marker"),)
        marker = os.path.join(d, "plasmalogin-marker")
        open(marker, "w").close()

        def link(target):
            if os.path.lexists(unit):
                os.remove(unit)
            os.symlink(os.path.join(d, target), unit)

        def detect(**kw):
            args = dict(dm_unit_path=unit, sddm_themes_dir=themes, plasmalogin_markers=none)
            args.update(kw)
            return set_wallpaper.detect_login_backend(**args)

        link("sddm.service")
        assert detect() == ("sddm", "sddm")
        assert detect(sddm_themes_dir=no_themes) == ("", "sddm")  # SDDM active but no themes to write to
        link("plasmalogin.service")
        assert detect() == ("plasmalogin", "plasmalogin")  # the link wins over installed SDDM themes
        link("gdm.service")
        assert detect() == ("", "gdm")
        link("display-manager-legacy.service")  # openSUSE
        suse = os.path.join(d, "default-displaymanager")
        assert detect(suse_default_link=suse) == ("", "display-manager-legacy")
        for name, expected in (("sddm", "sddm"), ("lightdm", "")):
            open(os.path.join(d, name), "w").close()
            os.symlink(os.path.join(d, name), os.path.join(d, "alternatives-link"))
            os.symlink(os.path.join(d, "alternatives-link"), suse)
            assert detect(suse_default_link=suse) == (expected, name)
            os.remove(suse); os.remove(os.path.join(d, "alternatives-link"))
        os.remove(unit)  # no systemd link: fall back to what is installed
        assert detect() == ("sddm", "sddm")
        assert detect(sddm_themes_dir=no_themes, plasmalogin_markers=(marker,)) == ("plasmalogin", "plasmalogin")
        assert detect(sddm_themes_dir=no_themes) == ("", "")
    print("  [✓] follows the display-manager link, falls back to installed files, flags unsupported managers")

def test_plasmalogin_apply():
    print("[*] Testing apply_plasmalogin_root() with a fake greeter home and config ...")
    import getpass, stat, subprocess
    me = getpass.getuser()

    def read_conf(conf, *groups_and_key):
        *groups, key = groups_and_key
        cmd = ["kreadconfig6", "--file", conf]
        for g in groups:
            cmd += ["--group", g]
        return subprocess.run(cmd + ["--key", key], capture_output=True, text=True).stdout.strip()

    def run_helper(src, home, conf):
        try:
            set_wallpaper.apply_plasmalogin_root(src, conf_path=conf, user=me, state_dir=home)
        except SystemExit as e:
            return e.code
        return None

    with tempfile.TemporaryDirectory() as d:
        home = os.path.join(d, "home"); os.mkdir(home)
        conf = os.path.join(d, "plasmalogin.conf")
        with open(conf, "w") as f:
            f.write("[Users]\n#RememberLastUser=true\n")
        dest_dir = os.path.join(home, set_wallpaper.PLASMALOGIN_WALLPAPER_DIRNAME)

        # Happy path: copied, 0644, config points at it, temp file removed
        src = os.path.join(d, "crop.png")
        Image.new("RGB", (8, 4), (10, 200, 30)).save(src)
        assert run_helper(src, home, conf) == 0
        dest = os.path.join(dest_dir, "login.png")
        assert os.path.isfile(dest) and not os.path.exists(src)
        assert stat.S_IMODE(os.stat(dest).st_mode) == 0o644
        assert stat.S_IMODE(os.stat(dest_dir).st_mode) == 0o755
        with Image.open(dest) as img:
            assert img.size == (8, 4) and img.getpixel((0, 0)) == (10, 200, 30)
        assert read_conf(conf, "Greeter", "WallpaperPluginId") == "org.kde.image"
        assert read_conf(conf, "Greeter", "Wallpaper", "org.kde.image", "General", "Image") == to_file_url(dest)

        # A new apply with another extension replaces the old file instead of piling up
        src = os.path.join(d, "crop.jpg")
        Image.new("RGB", (8, 4), (0, 0, 255)).save(src)
        assert run_helper(src, home, conf) == 0
        assert sorted(os.listdir(dest_dir)) == ["login.jpg"]
        assert read_conf(conf, "Greeter", "Wallpaper", "org.kde.image", "General", "Image").endswith("/login.jpg")

        # Many distributions ship no /etc/plasmalogin.conf: the one we create must be readable by the greeter
        new_conf = os.path.join(d, "new.conf")
        Image.new("RGB", (8, 4), (0, 0, 255)).save(src)
        assert run_helper(src, home, new_conf) == 0
        assert stat.S_IMODE(os.stat(new_conf).st_mode) == 0o644, oct(os.stat(new_conf).st_mode)
        assert read_conf(new_conf, "Greeter", "WallpaperPluginId") == "org.kde.image"

        # The source must be a regular file: symlinks and directories are refused, nothing changes
        secret = os.path.join(d, "secret.txt")
        with open(secret, "w") as f:
            f.write("not for the greeter")
        link = os.path.join(d, "link.png")
        os.symlink(secret, link)
        assert run_helper(link, home, conf) == 1
        assert run_helper(d, home, conf) == 1
        assert run_helper(os.path.join(d, "missing.png"), home, conf) == 1
        assert sorted(os.listdir(dest_dir)) == ["login.jpg"]

        # A symlink planted in place of our folder is replaced by a real folder, not followed
        elsewhere = os.path.join(d, "elsewhere"); os.mkdir(elsewhere)
        import shutil as _sh
        _sh.rmtree(dest_dir)
        os.symlink(elsewhere, dest_dir)
        src = os.path.join(d, "crop2.png")
        Image.new("RGB", (8, 4), (1, 2, 3)).save(src)
        assert run_helper(src, home, conf) == 0
        assert not os.path.islink(dest_dir) and os.listdir(elsewhere) == []
    print("  [✓] copies as 0644, writes Greeter keys, replaces old files, refuses links and non-files")

def test_root_writes_no_bytecode():
    print("[*] Testing that running as root leaves no __pycache__ ...")
    source = os.path.join(os.path.dirname(os.path.abspath(__file__)), "bin")
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX")}
    with tempfile.TemporaryDirectory() as d:
        for name in ("set_wallpaper.py", "color_manager.py"):
            shutil.copy(os.path.join(source, name), d)
        for uid in (0, 1000):
            code = f"import os, sys; os.geteuid = lambda: {uid}; sys.path.insert(0, {d!r}); sys.argv = ['x', '--status-context-menu']; " \
                   f"import runpy; runpy.run_path({os.path.join(d, 'set_wallpaper.py')!r}, run_name='__main__')"
            subprocess.run([sys.executable, "-c", code], env=env, capture_output=True)
            assert os.path.isdir(os.path.join(d, "__pycache__")) == (uid != 0), f"uid {uid}: {os.listdir(d)}"
    print("  [✓] no cache files as root, normal behaviour otherwise")

def test_theme_conf_update():
    print("[*] Testing update_theme_conf() ...")
    values, defaults = {"background": "new.png", "type": "image"}, {"showClock": "true"}
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "theme.conf.user")
        def run(before):
            if before is not None:
                with open(path, "wb") as f:
                    f.write(before)
            set_wallpaper.update_theme_conf(path, values, defaults)
            assert os.listdir(d) == ["theme.conf.user"] and os.stat(path).st_mode & 0o777 == 0o644
            with open(path, "rb") as f:
                return f.read()
        before = (b"# my notes\n[Other]\nbackground=keep.png\n\n[General]\nFontSize=12\n; hint\nbackground = old.png\n"
                  b"showClock=false\nName=\xc5\xbdalia \xff\nbroken line\n\n[Last]\nKey=1\n")
        after = run(before)
        assert after == before.replace(b"background = old.png", b"background=new.png").replace(
            b"\xff\n", b"\xff\ntype=image\n"), after.decode(errors="replace")
        assert run(None) == after, "a second run changed the file"
        assert run(b"[Other]\na=1\n") == b"[Other]\na=1\n[General]\nshowClock=true\nbackground=new.png\ntype=image\n"
        os.remove(path)
        assert run(None) == b"[General]\nshowClock=true\nbackground=new.png\ntype=image\n"
    print("  [✓] only our keys change; key case, comments and other sections are kept")

def test_lockscreen_settings():
    print("[*] Testing set_lockscreen_wallpaper() ...")
    if not shutil.which("kwriteconfig6"):
        print("  [-] skipped: kwriteconfig6 not found")
        return
    assert set_wallpaper.set_lockscreen_wallpaper("/tmp/a b.png", -5.55e-17, 0.25, 0.5, 1.0000000000000002, 90, True, False)
    group = ["--group", "Greeter", "--group", "Wallpaper", "--group", "org.kde.plasma.cropwallpaper", "--group", "General"]
    def read(key, groups=group):
        return subprocess.run(["kreadconfig6", "--file", "kscreenlockerrc", *groups, "--key", key],
                              capture_output=True, text=True, check=True).stdout.strip()
    got = {k: read(k) for k in ("Image", "CropX", "CropY", "CropWidth", "CropHeight", "Rotation", "FlipHorizontal", "FlipVertical")}
    assert got == {"Image": "file:///tmp/a%20b.png", "CropX": "0.0", "CropY": "0.25", "CropWidth": "0.5", "CropHeight": "1.0",
                   "Rotation": "90", "FlipHorizontal": "true", "FlipVertical": "false"}, got
    assert read("WallpaperPlugin", ["--group", "Greeter"]) == "org.kde.plasma.cropwallpaper"
    print("  [✓] all settings written, also when rounding gives a tiny negative position")

def test_cache_cleanup():
    print("[*] Testing that converted images in use are kept ...")
    import color_manager
    cache = color_manager.get_cache_dir()
    in_use = ["plain_1_srgb.png", "Žalia naktis_2_srgb.png", "a,b_3_srgb.png", "壁紙_4_srgb.png"]
    for name in in_use + ["unused_5_srgb.png"]:
        open(os.path.join(cache, name), "w").close()
    config = os.environ["XDG_CONFIG_HOME"]
    urls = [to_file_url(os.path.join(cache, name)) for name in in_use]
    with open(os.path.join(config, "plasma-org.kde.plasma.desktop-appletsrc"), "w", encoding="utf-8") as f:
        f.write("[Containments][1][Wallpaper]\n" + "".join(f"Image={u}\n" for u in urls[:3]))
    with open(os.path.join(config, "kscreenlockerrc"), "w", encoding="utf-8") as f:
        f.write(f"[Greeter]\nImage={urls[3]}\n")
    color_manager.clean_cache()
    assert sorted(os.listdir(cache)) == sorted(in_use), os.listdir(cache)
    print("  [✓] kept with accents, spaces, commas and other scripts; unused ones removed")

def test_login_dispatch():
    print("[*] Testing set_login_wallpaper() backend dispatch ...")
    calls = []
    orig = (set_wallpaper.set_sddm_wallpaper, set_wallpaper.set_plasmalogin_wallpaper)
    set_wallpaper.set_sddm_wallpaper = lambda *a, **k: calls.append("sddm") or True
    set_wallpaper.set_plasmalogin_wallpaper = lambda *a, **k: calls.append("plasmalogin") or True
    try:
        assert set_wallpaper.set_login_wallpaper("/tmp/x.png", backend="sddm") is True
        assert set_wallpaper.set_login_wallpaper("/tmp/x.png", backend="plasmalogin") is True
        assert set_wallpaper.set_login_wallpaper("/tmp/x.png", backend="") is False
    finally:
        set_wallpaper.set_sddm_wallpaper, set_wallpaper.set_plasmalogin_wallpaper = orig
    assert calls == ["sddm", "plasmalogin"], calls
    print("  [✓] sddm and plasmalogin routed to their backends, unsupported refused")

def test_missing_dependency_report():
    print("[*] Testing report_missing_dependency() shows a visible error ...")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PyQt6.QtWidgets import QMessageBox
    import io, contextlib
    shown = []
    original = QMessageBox.critical, set_wallpaper.dependency_install_hint
    set_wallpaper.dependency_install_hint = lambda: "sudo example install pyqt6"
    QMessageBox.critical = staticmethod(lambda parent, title, text: shown.append((title, text)))
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err):
            set_wallpaper.report_missing_dependency(ModuleNotFoundError("No module named 'PyQt6.QtQuick'"))
    finally:
        QMessageBox.critical, set_wallpaper.dependency_install_hint = original
    assert len(shown) == 1 and "PyQt6.QtQuick" in shown[0][1] and "sudo example install pyqt6" in shown[0][1], shown
    assert "PyQt6.QtQuick" in err.getvalue(), "message must also reach stderr for terminal users"
    hint = set_wallpaper.dependency_install_hint
    for release, ostree, expected in (
        ({"ID": "fedora"}, False, "sudo dnf install python3-pyqt6 "),
        ({"ID": "bazzite", "ID_LIKE": "fedora"}, True, "rpm-ostree install python3-pyqt6 "),
        ({"ID": "debian"}, False, "sudo apt install python3-pyqt6 python3-pyqt6.qtqml python3-pyqt6.qtquick "),
        ({"ID": "neon", "ID_LIKE": "ubuntu debian"}, False, "sudo apt install "),
        ({"ID": "cachyos", "ID_LIKE": "arch"}, False, "sudo pacman -S python-pyqt6 "),
        ({"ID": "opensuse-tumbleweed", "ID_LIKE": "opensuse suse"}, False,
         f"sudo zypper install python3{sys.version_info.minor}-PyQt6 "),
    ):
        assert hint(release, ostree).startswith(expected), (release, hint(release, ostree))
    assert hint({"ID": "somethingelse"}, False) == hint({}, False) == ""
    print("  [✓] dialog shown with module name and install hint, also printed to stderr")

def test_resolve_targets():
    print("[*] Testing CLI target resolution ...")
    r = set_wallpaper.resolve_targets
    assert r("sddm") == r("login") == {"login"}
    assert r("all") == {"desktop", "lockscreen", "login"}
    assert r("both") == {"desktop", "lockscreen"}
    assert r("desktop") == {"desktop"}
    assert r("desktop", ["desktop", "sddm"]) == r("desktop", ["desktop", "login"]) == {"desktop", "login"}
    assert r("all", ["sddm", "login"]) == {"login"}
    print("  [✓] sddm and login are the same target; all includes it once")

def test_sddm_theme_detection():
    print("[*] Testing get_active_sddm_theme() ...")
    theme = get_active_sddm_theme()
    print(f"  [✓] Detected active SDDM theme: '{theme}'")
    assert isinstance(theme, str)  # empty on systems without SDDM

def test_sddm_config_order():
    print("[*] Testing that SDDM's configuration is read in SDDM's order ...")
    with tempfile.TemporaryDirectory() as d:
        dirs = [os.path.join(d, "usr"), os.path.join(d, "etc")]
        def theme(files):
            shutil.rmtree(d)
            for folder in dirs:
                os.makedirs(folder)
            for name, content in files.items():
                with open(os.path.join(d, name), "w") as f:
                    f.write(content if "\n" in content else f"[Theme]\nCurrent={content}\n")
            return set_wallpaper.read_sddm_theme_setting(*dirs, os.path.join(d, "sddm.conf"))
        assert theme({}) is None
        assert theme({"etc/kde_settings.conf": "a", "sddm.conf": "b"}) == "b"
        assert theme({"etc/20-kubuntu.conf": "kubuntu", "etc/kde_settings.conf": "breeze"}) == "breeze"
        assert theme({"etc/kde_settings.conf": "a", "etc/zz.conf": "b"}) == "b"
        assert theme({"usr/00-distro.conf": "a", "usr/default.conf": "b", "etc/x": "c"}) == "c"
        assert theme({"usr/99-distro.conf": "a"}) == "a"
        assert theme({"etc/a.conf": "a", "etc/b.conf": "[Theme]\nFont=x\n[Users]\nCurrent=no\n"}) == "a"
        assert theme({"etc/a.conf": "stray=1\n[Theme]\n#Current=no\nCurrent = maya # note\nCurrent=last\n"}) == "last"
        assert theme({"etc/a.conf": "a", "sddm.conf": "[Theme]\nCurrent=\n"}) == ""
    print("  [✓] last value wins: /usr/lib, then /etc/sddm.conf.d, then /etc/sddm.conf")

def test_sddm_default_theme():
    print("[*] Testing SDDM's built-in default theme ...")
    with tempfile.TemporaryDirectory() as d:
        # Stand-in for Debian's sddm, whose built-in default is a link to another theme
        fake_sddm = os.path.join(d, "sddm")
        with open(fake_sddm, "w") as f:
            f.write('#!/bin/sh\n[ "$*" = --example-config ] || exit 1\n'
                    'printf "[Theme]\\n# Current theme name\\nCurrent=debian-theme\\n\\n[Users]\\nCurrent=no\\n"\n')
        os.chmod(fake_sddm, 0o755)
        themes = os.path.join(d, "themes")
        for name in ("breeze", "debian-breeze"):
            os.makedirs(os.path.join(themes, name))
        os.symlink(os.path.join(themes, "debian-breeze"), os.path.join(themes, "debian-theme"))

        original = set_wallpaper.read_sddm_theme_setting, os.environ["PATH"]
        try:
            os.environ["PATH"] = d + os.pathsep + original[1]
            set_wallpaper.read_sddm_theme_setting = lambda: None
            assert get_active_sddm_theme(themes) == "debian-theme"
            set_wallpaper.read_sddm_theme_setting = lambda: "breeze"
            assert get_active_sddm_theme(themes) == "breeze"  # a configured theme wins
            # SDDM uses its built-in theme here, which cannot show our image: no theme to change
            for unusable in ("", "not-installed"):
                set_wallpaper.read_sddm_theme_setting = lambda: unusable
                assert get_active_sddm_theme(themes) == "", unusable
        finally:
            set_wallpaper.read_sddm_theme_setting, os.environ["PATH"] = original

        src = os.path.join(d, "crop.png")
        Image.new("RGB", (8, 4), (1, 2, 3)).save(src)
        for unusable in ("", "not-installed"):
            try:
                set_wallpaper.apply_sddm_root(unusable, src, themes_dir=themes)
                assert False, "should have exited"
            except SystemExit as e:
                assert e.code == 1
        assert sorted(os.listdir(themes)) == ["breeze", "debian-breeze", "debian-theme"]
        try:
            set_wallpaper.apply_sddm_root("debian-theme", src, themes_dir=themes)
        except SystemExit as e:
            assert e.code == 0
        image = os.path.join(os.path.realpath(themes), "debian-breeze", "plasma_crop_wallpaper.png")
        assert os.path.isfile(image) and os.listdir(os.path.join(themes, "breeze")) == []
        with open(os.path.join(themes, "debian-breeze", "theme.conf.user")) as f:
            assert f"background={image}\n" in f.read()
    print("  [✓] the default theme is found, and the image is stored there with its full path")

def main():
    test_url_handling()
    test_export_cropped_image()
    test_export_rotation()
    test_find_qdbus()
    test_missing_dependency_report()
    test_is_sddm_available()
    test_detect_login_backend()
    test_plasmalogin_apply()
    test_login_dispatch()
    test_root_writes_no_bytecode()
    test_theme_conf_update()
    test_lockscreen_settings()
    test_cache_cleanup()
    test_resolve_targets()
    test_sddm_theme_detection()
    test_sddm_config_order()
    test_sddm_default_theme()
    print("\n[SUCCESS] All SDDM backend and URL unit tests passed!")

if __name__ == "__main__":
    main()
