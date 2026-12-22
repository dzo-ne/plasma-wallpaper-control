# Wallpaper Control for KDE Plasma 6

A standalone wallpaper plugin and management utility for KDE Plasma 6 that provides interactive image selection, panning, zooming, precision aspect-ratio cropping, and multi-surface synchronization.

<img width="1378" height="1038" alt="image" src="https://github.com/user-attachments/assets/facd7d28-4876-4a1e-89a1-387c4d820c04" />

## Features

- **Interactive Cropping and Panning**: Crop box with corner handles, rule-of-thirds grid, drag-to-pan, and `Ctrl + Wheel` zoom.
- **High-Quality Scaling**: Images are scaled once on the GPU to the screen's exact pixels with a Lanczos filter, keeping more fine detail than Plasma's default wallpaper at most sizes. Crops that match the screen's resolution are shown pixel-exact.
- **Rotation & Flip**: Rotate the image in 90° steps or flip it horizontally/vertically; both apply to the desktop, lockscreen, and login screen.
- **Screen & Custom Aspect Ratios**: Constrain crops to active display screen proportions (e.g. 16:9, 16:10, 21:9, 4:3, 1:1, 9:16) or freeform dimensions.
- **Seamless Dolphin Integration**: Integrates directly into Dolphin with a top-level "Set as Wallpaper…" context menu action to open the interactive crop & pan selector.
- **Desktop, Lockscreen & Login Screen Support**: Apply cropped wallpapers directly to the active desktop, lockscreen, login screen (SDDM or Plasma Login Manager), or all three simultaneously.
- **Privilege-Aware Elevation**: Uses PolicyKit (`pkexec`) to securely export and configure login screen wallpapers without running the whole app as root.
- **Color Profile Awareness**: Automatic detection and on-demand sRGB conversion for wide-gamut images (Display P3, Adobe RGB, Rec. 2020) to prevent desaturated rendering.
- **High-DPI & Multi-Monitor Support**: Resolution-independent normalized coordinate model ensures consistent wallpaper scaling across different display setups and rotations.

## Requirements

- **Desktop Environment**: KDE Plasma 6.0 or newer
- **Frameworks**: Qt 6, KDE Frameworks 6 (KF6)
- **Dependencies**: Python 3, PyQt6, Pillow (`python3-pillow` / `python-pillow`), Polkit (`pkexec` for login screen support)
- **Fedora**: install the full `python3-pyqt6` (not only `python3-pyqt6-base`) and `qt6-qttools` (provides `qdbus-qt6`).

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
4. If the login screen is selected, confirm the standard KDE authentication prompt to apply the wallpaper to the login screen.

## Uninstallation

To remove the wallpaper package and the Dolphin context menu:

```bash
./uninstall.sh
```

## Technical Documentation

For in-depth architectural specifications and implementation details:
- **[Frontend Architecture & Design Decisions](docs/FRONTEND.md)**: QtQuick/QML UI layer, coordinate geometry math, zero-flicker preview, and layout constraints.
- **[Backend Architecture & Design Decisions](docs/BACKEND.md)**: Python CLI bridge, DBus evaluation, LittleCMS color management, and session cache lifecycle.

## License

This project is licensed under the GNU General Public License v3.0 - see the [LICENSE](LICENSE) file for details.
