# Wallpaper Control for KDE Plasma 6

A standalone wallpaper plugin and management utility for KDE Plasma 6 that provides interactive image selection, panning, zooming, precision aspect-ratio cropping, and multi-surface synchronization.

<img width="1378" height="1038" alt="image" src="https://github.com/user-attachments/assets/200620f5-69d6-4b8f-a94f-640cfdc0eb93" />

## Features

- **Interactive Cropping and Panning**: Real-time interactive crop box with 4-corner resizing handles, rule-of-thirds grid, drag-and-pan positioning, and `Ctrl + Wheel` zoom. The settings canvas scales with the window, and plain mouse wheel scrolls the page.
- **Rotation**: Rotate the image clockwise or anticlockwise in 90° steps from the **Rotation** controls in the crop dialog or the Plasma settings page. Rotation applies to the desktop, lockscreen, and SDDM. On a quarter turn the crop box keeps its aspect ratio, stays near where you placed it, and fills the rotated image's width; a 180° turn keeps the selection exactly.
- **Screen & Custom Aspect Ratios**: Constrain crops to active display screen proportions (e.g. 16:9, 16:10, 21:9, 4:3, 1:1, 9:16) or freeform dimensions.
- **Seamless Dolphin Integration**: Integrates directly into Dolphin with a top-level "Set as Wallpaper…" context menu action to open the interactive crop & pan selector.
- **Desktop, Lockscreen & SDDM Support**: Apply cropped wallpapers directly to the active desktop, lockscreen, SDDM login screen, or all three simultaneously.
- **Privilege-Aware Elevation**: Uses PolicyKit (`pkexec`) to securely export and configure SDDM login screen wallpapers without running the whole app as root.
- **Color Profile Awareness**: Automatic detection and on-demand sRGB conversion for wide-gamut images (Display P3, Adobe RGB, Rec. 2020) to prevent desaturated rendering.
- **High-DPI & Multi-Monitor Support**: Resolution-independent normalized coordinate model ensures consistent wallpaper scaling across different display setups and rotations.

## Requirements

- **Desktop Environment**: KDE Plasma 6.0 or newer
- **Frameworks**: Qt 6, KDE Frameworks 6 (KF6)
- **Dependencies**: Python 3, PyQt6, Pillow (`python3-pillow` / `python-pillow`), Polkit (`pkexec` for SDDM support)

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
3. Choose an image, optionally rotate it with the **Rotation** buttons, adjust the crop box or aspect ratio under **Crop**, and click **Apply**.

### 2. From Dolphin File Manager
1. Right-click any image file in Dolphin.
2. Select **Set as Wallpaper…**
3. Optionally rotate the image with the **Rotation** buttons (top right), adjust the crop selection, check your desired targets (**Desktop**, **Lockscreen**, and/or **Login Screen (SDDM)**), and click **Apply**.
4. If SDDM is selected, confirm the standard KDE authentication prompt to apply the wallpaper to the login manager.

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
