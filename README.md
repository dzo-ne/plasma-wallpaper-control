# Wallpaper Control for KDE Plasma 6

A wallpaper plugin for KDE Plasma 6 with the controls the default one doesn't have: crop, rotate and flip any image, then apply it to your desktop, lock screen and login screen from one window.

Images are scaled on the GPU with a Lanczos filter, which keeps more fine detail than Plasma's default wallpaper at most sizes ([comparison](docs/IMAGE_QUALITY.md)). Your original files are never modified.

<img width="1378" height="1038" alt="image" src="https://github.com/user-attachments/assets/0d63b36e-3db7-4918-96ca-c5c594ea867c" />

## Features

- **Crop**: Drag the crop box, or resize it from any side or corner. Hold `Ctrl` to resize around the center. Use presets for your screen and common aspect ratios, or go freeform.
- **Rotate & Flip**: Turn the image in 90° steps, or flip it horizontally or vertically. One click undoes it all.
- **High Image Quality**: Keeps more fine detail than Plasma's default wallpaper at most sizes, including on high-DPI and multi-monitor setups.
- **Desktop, Lock Screen & Login Screen**: Apply to any of them, or all at once.
- **Dolphin Integration**: Right-click any image and choose "Set as Wallpaper…".
- **Accurate Colors**: Detects wide-gamut images (Display P3, Adobe RGB, Rec. 2020) and can convert them to sRGB so they don't look washed out.

## Requirements

- **Desktop Environment**: KDE Plasma 6.0 or newer
- **Frameworks**: Qt 6, KDE Frameworks 6 (KF6)
- **Dependencies**: Python 3, PyQt6 with its QML and Quick modules, Pillow, `qdbus` for Qt 6, and Polkit (`pkexec`, for the login screen)
- **Login screen**: SDDM or Plasma Login Manager, which KDE distributions use by default
- **Debian / Ubuntu / Kubuntu**: install `python3-pyqt6`, `python3-pyqt6.qtqml`, `python3-pyqt6.qtquick`, `python3-pil`, `pkexec` and `qdbus-qt6`.
- **Fedora**: install the full `python3-pyqt6` (not only `python3-pyqt6-base`) and `qt6-qttools` (provides `qdbus-qt6`), plus `python3-pillow`.
- **Arch**: install `python-pyqt6`, `python-pillow` and `qt6-tools`.
- **openSUSE**: install PyQt6 and Pillow for your Python version (such as `python313-PyQt6` and `python313-Pillow`), `qt6-tools-qdbus` and `pkexec`.

## Installation

### Method 1: Via KDE System Settings (Recommended)

1. Right-click your desktop and select **Configure Desktop and Wallpaper...**
2. Click **Get New Plugins...** / **Get New Wallpapers...**
3. Search for **Wallpaper Control** and click **Install**.
4. Select **Wallpaper Control** in the **Wallpaper Type** dropdown.

### Method 2: Automated Installation (from Git)

Run the included installation script to install the wallpaper package and configure the Dolphin context menu:

```bash
./install.sh
```

### Method 3: Manual Installation via `kpackagetool6`

```bash
# Install package
kpackagetool6 --type Plasma/Wallpaper --install .

# Upgrade existing package
kpackagetool6 --type Plasma/Wallpaper --upgrade .
```

## Usage

### 1. From Desktop Settings
1. Right-click the desktop and select **Configure Desktop and Wallpaper...**
2. In the **Wallpaper Type** dropdown, select **Wallpaper Control**.
3. Choose an image, optionally rotate or flip it with the **Rotate / flip** buttons, adjust the crop box or aspect ratio under **Crop**, and click **Apply**.

### 2. From Dolphin File Manager
1. Right-click any image file in Dolphin.
2. Select **Set as Wallpaper…**
3. Optionally rotate or flip the image with the **Rotate / flip** buttons (top right), adjust the crop selection, check your desired targets (**Desktop**, **Lockscreen**, and/or **Login Screen**), and click **Apply**.
4. If the login screen is selected, confirm the standard KDE authentication prompt to apply the wallpaper to the login screen. With SDDM, a login theme must be chosen in System Settings first, because SDDM's built-in one has a fixed background.

## Limitations

- Images are not rotated automatically. Rotation saved in a photo's metadata (EXIF) is ignored, so some phone photos open sideways. Turn them with the **Rotate / flip** buttons.

## Uninstallation

To remove the wallpaper package and the Dolphin context menu:

```bash
./uninstall.sh
```

## Technical Documentation

For in-depth architectural specifications and implementation details:
- **[Image Quality Comparison](docs/IMAGE_QUALITY.md)**: Measurements against Plasma's default wallpaper, resource use, and method.
- **[Frontend Architecture & Design Decisions](docs/FRONTEND.md)**: QtQuick/QML UI layer, coordinate geometry math, zero-flicker preview, and layout constraints.
- **[Backend Architecture & Design Decisions](docs/BACKEND.md)**: Python CLI bridge, DBus evaluation, LittleCMS color management, and session cache lifecycle.

## License

This project is licensed under the GNU General Public License v3.0 - see the [LICENSE](LICENSE) file for details.
