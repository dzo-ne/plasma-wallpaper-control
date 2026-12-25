#!/usr/bin/env python3
"""
CLI & Service Menu Helper for KDE Plasma 6 Wallpaper Control.
Allows setting wallpaper on Desktop, Lockscreen, SDDM Login Screen, or all three,
launching an interactive cropping window, or toggling Dolphin context menu integration.
"""

import math
import os
import platform
import sys
import shutil
import tempfile
import subprocess
import re
import argparse
from urllib.parse import quote, unquote

script_dir = os.path.dirname(os.path.abspath(__file__))
if script_dir not in sys.path:
    sys.path.insert(0, script_dir)

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False

if os.geteuid() == 0:
    # A root-owned __pycache__ in the user's plugin folder would make the next update or removal fail halfway
    sys.dont_write_bytecode = True

try:
    from color_manager import ensure_srgb_image, detect_color_profile, get_image_metadata, get_cache_dir
except ImportError:
    def ensure_srgb_image(p): return p, False
    def detect_color_profile(p): return {"is_non_srgb": False, "profile_name": "", "has_icc": False}
    def get_image_metadata(p): return {"is_non_srgb": False, "is_converted": False, "profile_name": "", "original_path": p}
    def get_cache_dir(): return "/tmp"

SERVICEMENU_DIR = os.path.expanduser("~/.local/share/kio/servicemenus")
SERVICEMENU_FILE = os.path.join(SERVICEMENU_DIR, "plasma_crop_wallpaper.desktop")

def from_file_url(url_or_path):
    if not url_or_path:
        return ""
    s = str(url_or_path)
    if s.startswith("file://localhost/"):
        raw_path = unquote(s[16:])
    elif s.startswith("file://"):
        raw_path = unquote(s[7:])
    else:
        raw_path = s
    resolved = os.path.abspath(os.path.expanduser(raw_path))
    if not os.path.exists(resolved):
        unquoted = os.path.abspath(os.path.expanduser(unquote(raw_path)))
        if unquoted != resolved and os.path.exists(unquoted):
            return unquoted
    return resolved

def to_file_url(path):
    if not path:
        return ""
    local_path = from_file_url(path)
    encoded_path = quote(local_path, safe="/:@&+$,~-_.!*'")
    return f"file://{encoded_path}"

ROTATE_TRANSPOSE = {
    90: Image.Transpose.ROTATE_270 if HAS_PIL else None,   # clockwise 90
    180: Image.Transpose.ROTATE_180 if HAS_PIL else None,
    270: Image.Transpose.ROTATE_90 if HAS_PIL else None,   # clockwise 270 == anticlockwise 90
}

def normalize_rotation(rotation):
    try:
        return int(round(float(rotation))) % 360 // 90 * 90
    except (TypeError, ValueError):
        return 0

def normalize_rotation_image(img, rotation):
    """Returns `img` rotated clockwise by `rotation` degrees (multiple of 90)."""
    rot = normalize_rotation(rotation)
    if rot == 0:
        return img
    return img.transpose(ROTATE_TRANSPOSE[rot])

def flip_image(img, flip_h=False, flip_v=False):
    """Returns `img` mirrored left to right (`flip_h`) and/or top to bottom (`flip_v`)."""
    if flip_h:
        img = img.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
    if flip_v:
        img = img.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
    return img

def export_cropped_image(image_path, crop_x=0.0, crop_y=0.0, crop_w=1.0, crop_h=1.0, output_path=None, rotation=0, flip_h=False, flip_v=False):
    """
    Renders and exports the cropped viewport to a physical static image file.
    The image is mirrored first (`flip_h`, `flip_v`), then rotated clockwise by `rotation`
    degrees; the normalized crop is relative to the resulting image.
    Applies sRGB conversion if needed for color fidelity.
    """
    raw_path = from_file_url(image_path)
    if not os.path.isfile(raw_path):
        raise FileNotFoundError(f"Source image not found: {raw_path}")

    # Use sRGB version if source has wide gamut
    source_to_open, _ = ensure_srgb_image(raw_path)

    if not HAS_PIL:
        # Fallback if Pillow is somehow unavailable: copy raw image
        if output_path is None:
            tmp_fd, output_path = tempfile.mkstemp(prefix="sddm_wallpaper_crop_", suffix=".png", dir="/tmp")
            os.close(tmp_fd)
        shutil.copy2(source_to_open, output_path)
        os.chmod(output_path, 0o644)
        return output_path

    with Image.open(source_to_open) as opened:
        img = normalize_rotation_image(flip_image(opened, flip_h, flip_v), rotation)
        orig_w, orig_h = img.size

        # Clamp normalized crop parameters
        u = max(0.0, min(1.0, float(crop_x)))
        v = max(0.0, min(1.0, float(crop_y)))
        wn = max(0.001, min(1.0 - u, float(crop_w)))
        hn = max(0.001, min(1.0 - v, float(crop_h)))

        px = int(round(u * orig_w))
        py = int(round(v * orig_h))
        pw = int(round(wn * orig_w))
        ph = int(round(hn * orig_h))

        left = max(0, min(orig_w - 1, px))
        top = max(0, min(orig_h - 1, py))
        right = max(left + 1, min(orig_w, px + pw))
        bottom = max(top + 1, min(orig_h, py + ph))

        cropped = img.crop((left, top, right, bottom))

        if output_path is None:
            tmp_fd, output_path = tempfile.mkstemp(prefix="sddm_wallpaper_crop_", suffix=".png", dir="/tmp")
            os.close(tmp_fd)

        if output_path.lower().endswith((".jpg", ".jpeg")):
            if cropped.mode in ("RGBA", "P"):
                cropped = cropped.convert("RGB")
            cropped.save(output_path, "JPEG", quality=95)
        else:
            cropped.save(output_path, "PNG", optimize=False)

        os.chmod(output_path, 0o644)
        return output_path

def is_sddm_available(themes_dir="/usr/share/sddm/themes"):
    """True if SDDM themes are installed (false e.g. on Plasma Login Manager systems)."""
    try:
        return any(os.path.isdir(os.path.join(themes_dir, d)) for d in os.listdir(themes_dir))
    except OSError:
        return False

# Login screen (display manager) backends. Detection is cheap, so it runs once per launch instead of
# being stored: the display manager can change after install (Fedora KDE moved from SDDM to the
# Plasma Login Manager).
def detect_login_backend(dm_unit_path="/etc/systemd/system/display-manager.service",
                         sddm_themes_dir="/usr/share/sddm/themes",
                         plasmalogin_markers=("/usr/bin/plasmalogin", "/etc/plasmalogin.conf"),
                         suse_default_link="/usr/lib/X11/displaymanagers/default-displaymanager"):
    """Detects the active login screen backend.

    Returns (backend_id, display_manager_name). backend_id is "sddm", "plasmalogin", or "" when the
    active display manager is not supported; display_manager_name names it for messages (may be "").
    """
    dm_name = ""
    if os.path.islink(dm_unit_path):
        dm_name = os.path.basename(os.path.realpath(dm_unit_path))
        if dm_name.endswith(".service"):
            dm_name = dm_name[:-len(".service")]
        if dm_name == "display-manager-legacy" and os.path.exists(suse_default_link):
            # openSUSE starts every display manager through this unit; an alternatives link names the real one
            dm_name = os.path.basename(os.path.realpath(suse_default_link))

    if dm_name == "sddm":
        return ("sddm" if is_sddm_available(sddm_themes_dir) else ""), dm_name
    if dm_name == "plasmalogin":
        return "plasmalogin", dm_name
    if dm_name:
        return "", dm_name  # gdm, lightdm, greetd, ...: not supported

    # No systemd display-manager link: fall back to what is installed
    if is_sddm_available(sddm_themes_dir):
        return "sddm", "sddm"
    if any(os.path.exists(m) for m in plasmalogin_markers):
        return "plasmalogin", "plasmalogin"
    return "", ""

def _sddm_theme_current(lines, current):
    """The last [Theme] Current value in `lines`, parsed like SDDM does, or `current` if there is none."""
    section = ""
    for line in lines:
        line = line.split("#", 1)[0].strip()
        if "=" in line:
            key, value = (part.strip() for part in line.split("=", 1))
            if section == "Theme" and key == "Current":
                current = value
        elif line.startswith("[") and line.endswith("]"):
            section = line[1:-1]
    return current

def read_sddm_theme_setting(sys_conf_dir="/usr/lib/sddm/sddm.conf.d", conf_dir="/etc/sddm.conf.d", conf_file="/etc/sddm.conf"):
    """
    The configured [Theme] Current value, or None if no file sets it. Reads the same files as SDDM (every file in the two folders, not
    only *.conf) in the same order, and the last value wins. See ConfigBase::load() in SDDM's source.
    """
    files = []
    for folder in (sys_conf_dir, conf_dir):
        if os.path.isdir(folder):
            files += [p for p in (os.path.join(folder, name) for name in sorted(os.listdir(folder))) if os.path.isfile(p)]
    files.append(conf_file)

    current = None
    for path in files:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                current = _sddm_theme_current(f, current)
        except OSError:
            pass  # missing or unreadable: SDDM skips it too
    return current

def builtin_sddm_theme():
    """The theme SDDM was built to use when no file sets one: "debian-theme" on Debian, empty on most systems."""
    try:
        # Prints SDDM's built-in defaults and exits; it does not start SDDM or read its configuration
        res = subprocess.run(["sddm", "--example-config"], capture_output=True, text=True, errors="replace", timeout=5)
    except (OSError, subprocess.SubprocessError):
        return ""
    return _sddm_theme_current(res.stdout.splitlines(), "")

NO_SDDM_THEME = "Choose a login screen theme in System Settings first."  # SDDM's built-in one has a fixed background

def get_active_sddm_theme(themes_dir="/usr/share/sddm/themes"):
    """Name of the active SDDM theme, or "" if SDDM uses its built-in one (none set, or it is not installed)."""
    current = read_sddm_theme_setting()
    if current is None:
        current = builtin_sddm_theme()
    if current and os.path.isdir(os.path.join(themes_dir, current)):
        return current
    return ""

def update_theme_conf(path, values, defaults):
    """
    Sets `values` in the [General] section of an SDDM theme.conf.user, and `defaults` where the key is missing.
    Everything else stays as it is: comments, other sections, and the case of keys, which matters to SDDM.
    The file is replaced in one step, so a failure leaves the old one intact.
    """
    lines = []
    if os.path.isfile(path):
        with open(path, encoding="utf-8", errors="surrogateescape") as f:
            lines = f.read().splitlines()

    section, found, insert_at = None, set(), None
    for i, line in enumerate(lines):
        text = line.strip()
        if text.startswith("[") and text.endswith("]"):
            section = text[1:-1].strip()
            if section == "General":
                insert_at = i + 1
        elif section == "General" and text and text[0] not in "#;" and "=" in text:
            key = text.split("=", 1)[0].strip()
            found.add(key)
            insert_at = i + 1
            if key in values:
                lines[i] = f"{key}={values[key]}"
    if insert_at is None:
        lines.append("[General]")
        insert_at = len(lines)
    lines[insert_at:insert_at] = [f"{k}={v}" for k, v in {**defaults, **values}.items() if k not in found]

    tmp_fd, tmp_path = tempfile.mkstemp(prefix=".theme.conf.user.", dir=os.path.dirname(path))
    try:
        with os.fdopen(tmp_fd, "w", encoding="utf-8", errors="surrogateescape") as f:
            f.write("\n".join(lines) + "\n")
        os.chmod(tmp_path, 0o644)
        os.replace(tmp_path, path)
    except BaseException:
        os.remove(tmp_path)
        raise

def apply_sddm_root(theme_name: str, temp_image_path: str, themes_dir="/usr/share/sddm/themes"):
    """
    Executed as root via pkexec.
    Copies cropped image into /usr/share/sddm/themes/<theme_name>/ and
    updates theme.conf.user with background and type settings.
    """
    if not os.path.isfile(temp_image_path):
        print(f"[!] Cropped image not found: {temp_image_path}", file=sys.stderr)
        sys.exit(1)

    theme_dir = os.path.join(themes_dir, theme_name)
    if not theme_name or not os.path.isdir(theme_dir):
        print(f"[!] SDDM theme directory not found: {theme_dir}", file=sys.stderr)
        sys.exit(1)

    theme_dir = os.path.realpath(theme_dir)  # Debian's and Ubuntu's default themes are links

    ext = os.path.splitext(temp_image_path)[1]
    if not ext:
        ext = ".png"
    dest_filename = f"plasma_crop_wallpaper{ext}"
    dest_path = os.path.join(theme_dir, dest_filename)

    try:
        shutil.copy2(temp_image_path, dest_path)
        os.chmod(dest_path, 0o644)
    except Exception as e:
        print(f"[!] Error copying wallpaper to {dest_path}: {e}", file=sys.stderr)
        sys.exit(1)

    conf_user = os.path.join(theme_dir, "theme.conf.user")
    try:
        # Full path: some themes, such as Debian's, load the image from another theme's folder
        update_theme_conf(conf_user, {"background": dest_path, "type": "image"}, {"showClock": "true"})
    except Exception as e:
        print(f"[!] Error writing {conf_user}: {e}", file=sys.stderr)
        sys.exit(1)

    try:
        if os.path.isfile(temp_image_path):
            os.remove(temp_image_path)
    except OSError:
        pass

    print(f"[✓] SDDM theme '{os.path.basename(theme_dir)}' updated with background '{dest_filename}'")
    sys.exit(0)

PLASMALOGIN_CONF = "/etc/plasmalogin.conf"
PLASMALOGIN_USER = "plasmalogin"
PLASMALOGIN_WALLPAPER_DIRNAME = "plasma-crop-wallpaper"
MAX_LOGIN_IMAGE_BYTES = 64 * 1024 * 1024

def _fail_root(message):
    print(f"[!] {message}", file=sys.stderr)
    sys.exit(1)

def apply_plasmalogin_root(temp_image_path: str, conf_path=PLASMALOGIN_CONF, user=PLASMALOGIN_USER, state_dir=None):
    """
    Executed as root via pkexec.
    Copies the cropped image into <plasmalogin home>/plasma-crop-wallpaper/ (owned by the greeter user,
    0644, SELinux label restored) and points the Plasma Login Manager greeter at it in
    /etc/plasmalogin.conf. Our own folder is used because the System Settings module wipes
    <plasmalogin home>/wallpapers/ on every save.
    """
    import pwd
    import stat

    try:
        pw = pwd.getpwnam(user)
    except KeyError:
        _fail_root(f"Plasma Login Manager user '{user}' not found")
    home = state_dir or pw.pw_dir
    if not os.path.isdir(home):
        _fail_root(f"Plasma Login Manager state directory not found: {home}")
    if not shutil.which("kwriteconfig6"):
        _fail_root("kwriteconfig6 not found")

    # The source path comes from the (unprivileged) caller: only accept a regular file, never a link
    try:
        st = os.lstat(temp_image_path)
    except OSError:
        _fail_root(f"Cropped image not found: {temp_image_path}")
    if not stat.S_ISREG(st.st_mode):
        _fail_root(f"Cropped image is not a regular file: {temp_image_path}")
    if st.st_size > MAX_LOGIN_IMAGE_BYTES:
        _fail_root(f"Cropped image is too large ({st.st_size} bytes)")
    ext = os.path.splitext(temp_image_path)[1].lower()
    if ext not in (".png", ".jpg", ".jpeg"):
        ext = ".png"

    dest_dir = os.path.join(home, PLASMALOGIN_WALLPAPER_DIRNAME)
    dest_path = os.path.join(dest_dir, "login" + ext)
    try:
        if os.path.islink(dest_dir):
            os.remove(dest_dir)
        os.makedirs(dest_dir, mode=0o755, exist_ok=True)
        os.chown(dest_dir, pw.pw_uid, pw.pw_gid)
        os.chmod(dest_dir, 0o755)
        for old in os.listdir(dest_dir):
            if old.startswith("login."):
                os.remove(os.path.join(dest_dir, old))

        # Copy into a newly created file (never move): a moved /tmp file would keep its tmp SELinux label
        src_fd = os.open(temp_image_path, os.O_RDONLY | os.O_NOFOLLOW)
        try:
            dst_fd = os.open(dest_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o644)
            try:
                while True:
                    chunk = os.read(src_fd, 1024 * 1024)
                    if not chunk:
                        break
                    os.write(dst_fd, chunk)
                os.fchown(dst_fd, pw.pw_uid, pw.pw_gid)
                os.fchmod(dst_fd, 0o644)
            finally:
                os.close(dst_fd)
        finally:
            os.close(src_fd)
    except OSError as e:
        _fail_root(f"Error copying wallpaper to {dest_path}: {e}")

    if shutil.which("restorecon"):
        subprocess.run(["restorecon", "-R", dest_dir], capture_output=True, check=False)

    wallpaper_group = ["--group", "Greeter", "--group", "Wallpaper", "--group", "org.kde.image", "--group", "General"]
    try:
        subprocess.run(["kwriteconfig6", "--file", conf_path, "--group", "Greeter",
                        "--key", "WallpaperPluginId", "org.kde.image"], check=True)
        subprocess.run(["kwriteconfig6", "--file", conf_path, *wallpaper_group,
                        "--key", "Image", to_file_url(dest_path)], check=True)
        subprocess.run(["kwriteconfig6", "--file", conf_path, *wallpaper_group,
                        "--key", "PreviewImage", "--delete"], check=True)
        # kwriteconfig6 creates a missing file as 0600, which the greeter's own user cannot read
        os.chmod(conf_path, 0o644)
    except (OSError, subprocess.CalledProcessError) as e:
        _fail_root(f"Error writing {conf_path}: {e}")

    try:
        os.remove(temp_image_path)
    except OSError:
        pass

    print(f"[✓] Plasma Login Manager greeter wallpaper set to '{dest_path}'")
    sys.exit(0)

def find_qdbus():
    """Returns the Qt 6 qdbus executable (`qdbus6` upstream, `qdbus-qt6` on Fedora), or None."""
    for name in ("qdbus6", "qdbus-qt6"):
        path = shutil.which(name)
        if path:
            return path
    return None

def clamp_crop(x, y, w, h):
    """Limits a normalized crop to 0..1. Rounding can give tiny negative positions such as -5e-17."""
    return tuple(max(0.0, min(1.0, float(v))) for v in (x, y, w, h))

def set_desktop_wallpaper(image_path, crop_x=0.0, crop_y=0.0, crop_w=1.0, crop_h=1.0, rotation=0, flip_h=False, flip_v=False):
    img_url = to_file_url(image_path)
    crop_x, crop_y, crop_w, crop_h = clamp_crop(crop_x, crop_y, crop_w, crop_h)

    js_script = f"""
    var allDesktops = desktops();
    for (var i = 0; i < allDesktops.length; i++) {{
        var d = allDesktops[i];
        d.wallpaperPlugin = "org.kde.plasma.cropwallpaper";
        d.currentConfigGroup = Array("Wallpaper", "org.kde.plasma.cropwallpaper", "General");
        d.writeConfig("Image", "{img_url}");
        d.writeConfig("CropX", {crop_x});
        d.writeConfig("CropY", {crop_y});
        d.writeConfig("CropWidth", {crop_w});
        d.writeConfig("CropHeight", {crop_h});
        d.writeConfig("Rotation", {normalize_rotation(rotation)});
        d.writeConfig("FlipHorizontal", {"true" if flip_h else "false"});
        d.writeConfig("FlipVertical", {"true" if flip_v else "false"});
    }}
    """
    qdbus = find_qdbus()
    if qdbus is None:
        print("[!] Error setting desktop wallpaper via DBus: neither 'qdbus6' nor 'qdbus-qt6' was found (install the Qt 6 tools package, e.g. qt6-qttools on Fedora)")
        return False
    try:
        subprocess.run([qdbus, "org.kde.plasmashell", "/PlasmaShell", "org.kde.PlasmaShell.evaluateScript", js_script], check=True)
        print(f"[✓] Desktop wallpaper updated to: {img_url}")
        return True
    except Exception as e:
        print(f"[!] Error setting desktop wallpaper via DBus: {e}")
        return False

def set_lockscreen_wallpaper(image_path, crop_x=0.0, crop_y=0.0, crop_w=1.0, crop_h=1.0, rotation=0, flip_h=False, flip_v=False):
    img_url = to_file_url(image_path)
    crop_x, crop_y, crop_w, crop_h = clamp_crop(crop_x, crop_y, crop_w, crop_h)
    plugin = "org.kde.plasma.cropwallpaper"
    settings = {
        "Image": img_url,
        "CropX": crop_x, "CropY": crop_y, "CropWidth": crop_w, "CropHeight": crop_h,
        "Rotation": normalize_rotation(rotation),
        "FlipHorizontal": "true" if flip_h else "false",
        "FlipVertical": "true" if flip_v else "false",
    }

    def write(groups, key, value):
        cmd = ["kwriteconfig6", "--file", "kscreenlockerrc"]
        for group in groups:
            cmd += ["--group", group]
        # "--": a value starting with "-" is not an option
        subprocess.run(cmd + ["--key", key, "--", str(value)], check=True)

    try:
        for key, value in settings.items():
            write(("Greeter", "Wallpaper", plugin, "General"), key, value)
        write(("Greeter",), "WallpaperPlugin", plugin)  # last, so a failure above does not switch the plugin
        print(f"[✓] Lockscreen wallpaper updated to: {img_url}")
        return True
    except Exception as e:
        print(f"[!] Error setting lockscreen wallpaper via kwriteconfig6: {e}")
        return False

def set_sddm_wallpaper(image_path, crop_x=0.0, crop_y=0.0, crop_w=1.0, crop_h=1.0, rotation=0, flip_h=False, flip_v=False):
    """Crops and exports the image, then prompts for root permissions via pkexec to update SDDM."""
    theme = get_active_sddm_theme()
    if not theme:
        print(f"[!] {NO_SDDM_THEME}")
        return False
    try:
        temp_crop = export_cropped_image(image_path, crop_x, crop_y, crop_w, crop_h, rotation=rotation, flip_h=flip_h, flip_v=flip_v)
    except Exception as e:
        print(f"[!] Error exporting cropped image for SDDM: {e}")
        return False

    script_path = os.path.abspath(__file__)

    if not shutil.which("pkexec") and not shutil.which("sudo"):
        print("[!] No privilege escalation tool (pkexec/sudo) found.")
        return False

    cmd = ["pkexec", sys.executable, script_path, "--internal-sddm-apply", theme, temp_crop]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0:
            print(f"[✓] SDDM Login Screen wallpaper updated successfully.")
            return True
        else:
            err_msg = res.stderr.strip() or res.stdout.strip()
            print(f"[!] SDDM update cancelled or failed (exit code {res.returncode}): {err_msg}")
            return False
    except Exception as e:
        print(f"[!] Error executing privileged SDDM update: {e}")
        return False
    finally:
        if os.path.isfile(temp_crop):
            try:
                os.remove(temp_crop)
            except OSError:
                pass

def set_plasmalogin_wallpaper(image_path, crop_x=0.0, crop_y=0.0, crop_w=1.0, crop_h=1.0, rotation=0, flip_h=False, flip_v=False):
    """Crops and exports the image, then prompts for root permissions via pkexec to update the Plasma Login Manager."""
    if not shutil.which("pkexec"):
        print("[!] pkexec not found: cannot update the Plasma Login Manager wallpaper.")
        return False
    try:
        temp_crop = export_cropped_image(image_path, crop_x, crop_y, crop_w, crop_h, rotation=rotation, flip_h=flip_h, flip_v=flip_v)
    except Exception as e:
        print(f"[!] Error exporting cropped image for the Plasma Login Manager: {e}")
        return False

    cmd = ["pkexec", sys.executable, os.path.abspath(__file__), "--internal-plasmalogin-apply", temp_crop]
    try:
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode == 0:
            print("[✓] Plasma Login Manager wallpaper updated successfully.")
            return True
        err_msg = res.stderr.strip() or res.stdout.strip()
        print(f"[!] Plasma Login Manager update cancelled or failed (exit code {res.returncode}): {err_msg}")
        return False
    except Exception as e:
        print(f"[!] Error executing privileged Plasma Login Manager update: {e}")
        return False
    finally:
        if os.path.isfile(temp_crop):
            try:
                os.remove(temp_crop)
            except OSError:
                pass

def set_login_wallpaper(image_path, crop_x=0.0, crop_y=0.0, crop_w=1.0, crop_h=1.0, rotation=0, backend=None, flip_h=False, flip_v=False):
    """Applies the cropped image to the login screen of the detected (or given) backend."""
    if backend is None:
        backend, dm_name = detect_login_backend()
    else:
        dm_name = backend
    if backend == "sddm":
        return set_sddm_wallpaper(image_path, crop_x, crop_y, crop_w, crop_h, rotation, flip_h, flip_v)
    if backend == "plasmalogin":
        return set_plasmalogin_wallpaper(image_path, crop_x, crop_y, crop_w, crop_h, rotation, flip_h, flip_v)
    name = dm_name or "unknown"
    print(f"[!] Login screen wallpaper is not supported for display manager '{name}'.")
    return False

def is_context_menu_enabled():
    return os.path.exists(SERVICEMENU_FILE)

def heal_legacy_context_menu():
    """
    Auto-heals legacy context menu configuration:
    If a previous version (e.g. v1.1.0) disabled KDE's built-in wallpaperfileitemaction
    in ~/.config/kservicemenurc, restore it back to true and refresh the sycoca cache.
    """
    rc_path = os.path.expanduser("~/.config/kservicemenurc")
    if not os.path.isfile(rc_path):
        return False
    try:
        with open(rc_path, "r", encoding="utf-8", errors="ignore") as f:
            content = f.read()
        if re.search(r"^\s*wallpaperfileitemaction\s*=\s*false", content, re.MULTILINE | re.IGNORECASE):
            subprocess.run(["kwriteconfig6", "--file", "kservicemenurc", "--group", "Show", "--key", "wallpaperfileitemaction", "true"], capture_output=True)
            subprocess.run(["kbuildsycoca6", "--noincremental"], capture_output=True)
            print("[✓] Restored legacy disabled 'wallpaperfileitemaction' to true in kservicemenurc")
            return True
    except Exception:
        pass
    return False

def enable_context_menu():
    # Heal any legacy wallpaperfileitemaction=false configuration
    heal_legacy_context_menu()

    script_dir = os.path.dirname(os.path.abspath(__file__))
    project_dir = os.path.dirname(script_dir)
    src_desktop = os.path.join(project_dir, "servicemenus", "plasma_crop_wallpaper.desktop")
    os.makedirs(SERVICEMENU_DIR, exist_ok=True)
    
    bin_path = os.path.abspath(__file__)
    with open(src_desktop, "r") as f:
        content = f.read()
    content = content.replace("@SET_WALLPAPER_BIN@", bin_path)
    with open(SERVICEMENU_FILE, "w") as f:
        f.write(content)
    os.chmod(SERVICEMENU_FILE, 0o755)
    
    subprocess.run(["kbuildsycoca6", "--noincremental"], capture_output=True)
    print(f"[✓] Dolphin context menu enabled at: {SERVICEMENU_FILE}")
    return True

def disable_context_menu():
    if os.path.exists(SERVICEMENU_FILE):
        os.remove(SERVICEMENU_FILE)
    # Ensure default KDE wallpaperfileitemaction plugin is enabled (cleanup any legacy disable)
    subprocess.run(["kwriteconfig6", "--file", "kservicemenurc", "--group", "Show", "--key", "wallpaperfileitemaction", "true"], capture_output=True)
    subprocess.run(["kbuildsycoca6", "--noincremental"], capture_output=True)
    print("[✓] Dolphin context menu disabled.")
    return True

def toggle_context_menu():
    if is_context_menu_enabled():
        disable_context_menu()
    else:
        enable_context_menu()

def dependency_install_hint(os_release=None, ostree=None):
    """The command that installs PyQt6 and Pillow on this distribution, or "" if it is not a known one."""
    if os_release is None:
        try:
            os_release = platform.freedesktop_os_release()
        except OSError:
            os_release = {}
    if ostree is None:
        ostree = os.path.exists("/run/ostree-booted")
    family = {os_release.get("ID", ""), *os_release.get("ID_LIKE", "").split()}
    if "fedora" in family:
        if ostree:
            return "rpm-ostree install python3-pyqt6 python3-pillow   (then restart the computer)"
        return "sudo dnf install python3-pyqt6 python3-pillow"
    if family & {"debian", "ubuntu"}:
        return "sudo apt install python3-pyqt6 python3-pyqt6.qtqml python3-pyqt6.qtquick python3-pil"
    if "arch" in family:
        return "sudo pacman -S python-pyqt6 python-pillow"
    if family & {"suse", "opensuse"}:
        python = f"python{sys.version_info.major}{sys.version_info.minor}"  # packages exist per Python version
        return f"sudo zypper install {python}-PyQt6 {python}-Pillow"
    return ""

def report_missing_dependency(error):
    """Shows a missing-dependency error where the user can see it.

    The Dolphin service menu starts this script without a terminal, so a bare traceback is invisible.
    """
    message = (f"Wallpaper Control cannot start: {error}\n\n"
               "The full PyQt6 package (with the QML/Quick modules) is required.")
    hint = dependency_install_hint()
    if hint:
        message += f" To install it, run:\n{hint}"
    print(f"[!] {message}", file=sys.stderr)
    try:
        from PyQt6.QtWidgets import QApplication, QMessageBox
        app = QApplication.instance() or QApplication(sys.argv)
        QMessageBox.critical(None, "Wallpaper Control", message)
        return
    except Exception:
        pass
    for cmd in (["kdialog", "--error", message, "--title", "Wallpaper Control"],
                ["notify-send", "Wallpaper Control", message]):
        if shutil.which(cmd[0]):
            subprocess.run(cmd, check=False)
            return

def launch_crop_dialog(image_path):
    try:
        from PyQt6.QtWidgets import QApplication
        from PyQt6.QtQuick import QQuickView
    except ImportError as e:
        report_missing_dependency(e)
        sys.exit(1)
    from PyQt6.QtCore import QUrl, QObject, pyqtSlot, pyqtProperty, pyqtSignal

    # Detected once per launch: the checkbox label and every apply below share this result
    login_backend, login_manager = detect_login_backend()
    login_hint = ""  # why the login screen cannot be changed, if there is something the user can do about it
    if login_backend == "sddm" and not get_active_sddm_theme():
        login_backend, login_hint = "", NO_SDDM_THEME

    raw_path = from_file_url(image_path)
    img_url = to_file_url(raw_path)

    app = QApplication(sys.argv)
    view = QQuickView()
    view.setTitle("Wallpaper Control")
    view.setResizeMode(QQuickView.ResizeMode.SizeRootObjectToView)

    class Bridge(QObject):
        contextMenuChanged = pyqtSignal()

        @pyqtSlot(float, float, float, float, str, bool, bool, bool, int, bool, bool, result=bool)
        def applyTargets(self, x, y, w, h, chosen_path, do_desktop, do_lockscreen, do_login, rotation, flip_h, flip_v):
            target = chosen_path if chosen_path else raw_path
            success = True
            if do_desktop:
                if not set_desktop_wallpaper(target, x, y, w, h, rotation, flip_h, flip_v):
                    success = False
            if do_lockscreen:
                if not set_lockscreen_wallpaper(target, x, y, w, h, rotation, flip_h, flip_v):
                    success = False
            if do_login:
                if not set_login_wallpaper(target, x, y, w, h, rotation, backend=login_backend, flip_h=flip_h, flip_v=flip_v):
                    success = False
            return success

        @pyqtSlot(float, float, float, float)
        @pyqtSlot(float, float, float, float, str)
        def applyDesktop(self, x, y, w, h, chosen_path=""):
            target = chosen_path if chosen_path else raw_path
            set_desktop_wallpaper(target, x, y, w, h)

        @pyqtSlot(float, float, float, float)
        @pyqtSlot(float, float, float, float, str)
        def applyLockscreen(self, x, y, w, h, chosen_path=""):
            target = chosen_path if chosen_path else raw_path
            set_lockscreen_wallpaper(target, x, y, w, h)

        @pyqtSlot(float, float, float, float)
        @pyqtSlot(float, float, float, float, str)
        def applyBoth(self, x, y, w, h, chosen_path=""):
            target = chosen_path if chosen_path else raw_path
            set_desktop_wallpaper(target, x, y, w, h)
            set_lockscreen_wallpaper(target, x, y, w, h)

        @pyqtSlot(float, float, float, float)
        @pyqtSlot(float, float, float, float, str)
        def applySDDM(self, x, y, w, h, chosen_path=""):
            target = chosen_path if chosen_path else raw_path
            set_sddm_wallpaper(target, x, y, w, h)

        @pyqtSlot(str, result=str)
        def getImageInfo(self, path):
            import json
            p = from_file_url(path)
            meta = get_image_metadata(p)
            meta["original_url"] = to_file_url(meta["original_path"])
            return json.dumps(meta)

        @pyqtSlot(str, result=str)
        def convertToSrgb(self, path):
            p = from_file_url(path)
            conv_p, _ = ensure_srgb_image(p)
            return to_file_url(conv_p)

        @pyqtSlot(bool)
        def setContextMenuEnabled(self, enabled):
            if enabled:
                enable_context_menu()
            else:
                disable_context_menu()
            self.contextMenuChanged.emit()

        @pyqtProperty(str, constant=True)
        def loginBackend(self):
            return login_backend

        @pyqtProperty(str, constant=True)
        def loginManagerName(self):
            return login_manager

        @pyqtProperty(str, constant=True)
        def loginHint(self):
            return login_hint

        @pyqtProperty(bool, notify=contextMenuChanged)
        def isContextMenuEnabled(self):
            return is_context_menu_enabled()

        @pyqtSlot()
        def closeWindow(self):
            app.quit()

    bridge = Bridge()
    view.rootContext().setContextProperty("wallpaperBridge", bridge)

    script_dir = os.path.dirname(os.path.abspath(__file__))
    project_dir = os.path.dirname(script_dir)
    dialog_qml = os.path.join(project_dir, "contents", "ui", "CropDialogWindow.qml")

    view.setSource(QUrl.fromLocalFile(dialog_qml))
    root_obj = view.rootObject()
    if root_obj:
        root_obj.setProperty("cfg_Image", img_url)
        meta = get_image_metadata(raw_path)
        if meta.get("is_non_srgb"):
            root_obj.setProperty("isWideGamutImage", True)
            root_obj.setProperty("detectedProfileName", meta.get("profile_name", "Display P3"))

    from PyQt6.QtCore import QSize, QPoint
    from PyQt6.QtGui import QImageReader, QGuiApplication

    # Wide enough for all controls, which depends on the font and style
    min_w = 850
    if root_obj:
        min_w = max(min_w, math.ceil(root_obj.property("minimumContentWidth") or 0))
    min_h = 650

    # Dynamically compute optimal dialog size based on screen geometry and image aspect ratio
    target_w = 1050
    target_h = 780
    screen = QGuiApplication.primaryScreen()
    screen_geo = screen.availableGeometry() if screen else None

    if screen_geo:
        max_w = int(screen_geo.width() * 0.90)
        max_h = int(screen_geo.height() * 0.88)
        min_w = min(min_w, max_w)
        min_h = min(min_h, max_h)

        if os.path.isfile(raw_path):
            reader = QImageReader(raw_path)
            img_size = reader.size()
            if img_size.isValid() and img_size.width() > 0 and img_size.height() > 0:
                aspect = img_size.width() / img_size.height()
                chrome_h = 200
                chrome_w = 40
                avail_w = max_w - chrome_w
                avail_h = max_h - chrome_h

                if aspect >= 1.0:
                    # Landscape image
                    canvas_h = min(680, avail_h)
                    canvas_w = int(canvas_h * aspect)
                    if canvas_w > avail_w:
                        canvas_w = avail_w
                        canvas_h = int(canvas_w / aspect)
                    target_w = max(min_w, min(max_w, canvas_w + chrome_w))
                    target_h = max(min_h, min(max_h, canvas_h + chrome_h))
                else:
                    # Portrait image (maximize canvas height, ensure toolbar fits)
                    canvas_h = min(740, avail_h)
                    canvas_w = int(canvas_h * aspect)
                    target_w = max(min_w, min(max_w, max(canvas_w + chrome_w, min_w)))
                    target_h = max(min_h, min(max_h, canvas_h + chrome_h))

    view.setMinimumSize(QSize(min_w, min_h))
    view.resize(target_w, target_h)

    # Center window on active desktop screen
    if screen_geo:
        x = screen_geo.x() + (screen_geo.width() - target_w) // 2
        y = screen_geo.y() + (screen_geo.height() - target_h) // 2
        view.setPosition(QPoint(x, y))

    view.show()
    sys.exit(app.exec())

def resolve_targets(target, targets=None):
    """Maps --target/--targets to a set of {desktop, lockscreen, login}; 'sddm' is an alias for 'login'."""
    if targets:
        chosen = set(targets)
    else:
        chosen = {
            "desktop": {"desktop"},
            "lockscreen": {"lockscreen"},
            "both": {"desktop", "lockscreen"},
            "all": {"desktop", "lockscreen", "login"},
        }.get(target, {target})
    if "sddm" in chosen:
        chosen.discard("sddm")
        chosen.add("login")
    return chosen

def main():
    parser = argparse.ArgumentParser(description="Set Wallpaper Control wallpaper and manage Dolphin context menu in KDE Plasma 6")
    parser.add_argument("image", nargs="?", default="", help="Path to image file")
    parser.add_argument("--target", choices=["desktop", "lockscreen", "login", "sddm", "both", "all"], default="desktop", help="Where to apply wallpaper; login (alias sddm) is the login screen (default: desktop)")
    parser.add_argument("--targets", nargs="+", choices=["desktop", "lockscreen", "login", "sddm"], help="Multiple targets to apply wallpaper (e.g. --targets desktop login)")
    parser.add_argument("--crop", action="store_true", help="Launch interactive crop selector dialog")
    parser.add_argument("--convert-image", action="store_true", help="Convert non-sRGB image to sRGB cache and print URL")
    parser.add_argument("--get-info", action="store_true", help="Get JSON metadata about image and color profile")
    parser.add_argument("--enable-context-menu", action="store_true", help="Enable Dolphin context menu action")
    parser.add_argument("--disable-context-menu", action="store_true", help="Disable Dolphin context menu action")
    parser.add_argument("--toggle-context-menu", action="store_true", help="Toggle Dolphin context menu action")
    parser.add_argument("--status-context-menu", action="store_true", help="Print Dolphin context menu active status")
    parser.add_argument("--heal", action="store_true", help="Heal legacy context menu configuration if disabled by earlier versions")
    parser.add_argument("--internal-sddm-apply", nargs=2, metavar=("THEME", "TEMP_IMAGE"), help=argparse.SUPPRESS)
    parser.add_argument("--internal-plasmalogin-apply", metavar="TEMP_IMAGE", help=argparse.SUPPRESS)

    args = parser.parse_args()

    # Privileged internal helper invocation
    if args.internal_sddm_apply:
        theme, temp_img = args.internal_sddm_apply
        apply_sddm_root(theme, temp_img)
        return

    if args.internal_plasmalogin_apply:
        apply_plasmalogin_root(args.internal_plasmalogin_apply)
        return

    if args.heal:
        heal_legacy_context_menu()
        return

    if args.enable_context_menu:
        enable_context_menu()
        return
    if args.disable_context_menu:
        disable_context_menu()
        return
    if args.toggle_context_menu:
        toggle_context_menu()
        return
    if args.status_context_menu:
        status = is_context_menu_enabled()
        print(f"Context menu enabled: {status}")
        return

    if not args.image:
        parser.print_help()
        return

    if args.get_info:
        import json
        raw_p = from_file_url(args.image)
        meta = get_image_metadata(raw_p)
        meta["original_url"] = to_file_url(meta["original_path"])
        print(json.dumps(meta))
        return

    if args.convert_image:
        raw_p = from_file_url(args.image)
        conv_p, converted = ensure_srgb_image(raw_p)
        print(to_file_url(conv_p))
        return

    if args.crop:
        launch_crop_dialog(args.image)
        return

    targets = resolve_targets(args.target, args.targets)

    if "desktop" in targets:
        set_desktop_wallpaper(args.image)
    if "lockscreen" in targets:
        set_lockscreen_wallpaper(args.image)
    if "login" in targets:
        backend, _ = detect_login_backend()  # once per run
        set_login_wallpaper(args.image, backend=backend)

if __name__ == "__main__":
    main()
