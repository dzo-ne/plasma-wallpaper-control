# Frontend Architecture & Design Decisions

This document details the QtQuick/QML frontend architecture, UI layout constraints, interactive canvas geometry, system interactions, and all frontend-specific design choices and intentional omissions for the **Wallpaper Control** plugin.

---

## 1. Component Overview & Scoping

The frontend consists of three decoupled QML components:

| Component | File Path | Context & Scope |
| :--- | :--- | :--- |
| **Wallpaper View** | `contents/ui/main.qml` | Desktop background rendering component instantiated by Plasma Shell. Scales the cropped region with a Lanczos shader and shows it on the desktop/lockscreen. |
| **Desktop Settings UI** | `contents/ui/config.qml` | Embedded configuration page rendered within KDE's "Configure Desktop and Wallpaper..." dialog. Contains full settings including the Dolphin context menu toggle, color profile fix, fallback matte color, and aspect ratio selector. |
| **Standalone Crop Dialog** | `contents/ui/CropDialogWindow.qml` | Standalone window launched from the Dolphin context menu (`--crop`) or CLI. Focused strictly on interactive cropping and immediate wallpaper application. |

### Design Choice: Standalone Dialog vs Desktop Settings Scoping
- **Decision:** The standalone dialog (`CropDialogWindow.qml`) is kept minimal, distraction-free, and dedicated solely to cropping and applying wallpapers.
- **Intentional Omission:** **The Dolphin context menu checkbox is intentionally omitted from `CropDialogWindow.qml`.** System integration settings belong exclusively in the desktop settings page (`config.qml`).

---

## 2. Interactive Canvas & Coordinate Transformations

To eliminate drift and ensure resolution independence across multi-monitor setups, high-DPI displays, and screen rotations, all geometry is modeled mathematically across three decoupled coordinate spaces:

```
[Raw Image Space: (0..W_i, 0..H_i)]
                 │
                 ▼  (Normalized Space: u = x / W_i, v = y / H_i ∈ [0.0, 1.0])
[KConfigXT / Properties: CropX, CropY, CropWidth, CropHeight]
                 │
                 ▼  (Canvas Viewport Space: Scale factor s = min(W_c / W_i, H_c / H_i))
[Interactive Viewport: x_disp = X_off + u * W_disp, y_disp = Y_off + v * H_disp]
```

### Mathematical Formulations
1. **Aspect-Fit Display Projection:**
   $$s = \min\left(\frac{W_c}{W_i}, \frac{H_c}{H_i}\right), \quad W_d = W_i \cdot s, \quad H_d = H_i \cdot s$$
   $$X_d = \frac{W_c - W_d}{2}, \quad Y_d = \frac{H_c - H_d}{2}$$
2. **Normalized Drag & Panning:**
   $$u_{\text{new}} = \text{clamp}\left(u + \frac{\Delta x}{W_d}, 0, 1 - w_n\right), \quad v_{\text{new}} = \text{clamp}\left(v + \frac{\Delta y}{H_d}, 0, 1 - h_n\right)$$
3. **Screen Aspect Ratio Constraint:**
   $$\frac{w_n}{h_n} = R_{\text{target}} \cdot \frac{H_i}{W_i}$$

---

### Rotation and Flip
`Rotation` (0/90/180/270 degrees clockwise) and the flips (`FlipHorizontal`/`FlipVertical`) are applied before cropping, so `CropX/Y/Width/Height` are normalized relative to the **flipped and rotated (displayed) image**. `contents/ui/rotation.js` (`.pragma library`) holds the pure helpers shared by all three components:

- `rotatedSize(iw, ih, rot)`: displayed size; width and height swap at 90/270. All crop math in `config.qml` and `CropDialogWindow.qml` (viewport, `fitToScreenCrop`, `enforceCurrentAspectRatio`, info label) uses this rotated size, never the raw `implicitWidth`/`implicitHeight` directly.
- `projectCrop(crop, delta)`: exact projection of a box when the image turns by `delta`. Clockwise 90: `(1-y-h, x, h, w)`; anticlockwise 90: `(y, 1-x-w, h, w)`; 180: `(1-x-w, 1-y-h, w, h)`.
- `rotateCrop(crop, delta, imgW, imgH, targetAspect)`: what the rotate buttons use. 180° is exact. On a quarter turn the box keeps its aspect (the locked ratio, or the box's own pixel aspect in Free mode) and grows to the largest size that fits the rotated image, usually the full width. It is placed around the projected box centre and shifted minimally to stay inside the image. Rotating never calls `fitToScreenCrop`/`enforceCurrentAspectRatio` (those only run on image load or explicit user actions).
- `flipCrop(crop, h, v)`: mirrors a box with its image.
- `toggleFlip(flipH, flipV, rot, displayedHorizontally)`: what the flip buttons use. The stored flags mirror the raw file **before** rotation (like `Image.mirror`/`mirrorVertically`), so at 90/270 flipping the displayed image horizontally toggles `FlipVertical` and vice versa.
- `resetImage()` in both windows undoes the rotation and then the flips through the same helpers, so the crop box follows the image. It leaves the aspect ratio mode alone, unlike `resetCrop()`, which only touches the crop box.
- `cropToRaw(crop, rot, flipH, flipV)`: inverse rotation, then inverse flip, to raw-file space, used by `main.qml` to compute `rawCrop`.

### Scaling Quality
`imageProbe` decodes the whole image at full size. `scaledImage` (`ShaderEffect`, `lanczos.frag`) resamples the crop from it to exact device pixels with a Lanczos-3 filter, including rotation and flips. `wallpaperView` (`ShaderEffectSource`) shows and caches the result, so the filter runs only when the image, crop or size changes.

**Releasing the image:** one second after the last change, `wallpaperView` draws a final update, and only its `scheduledUpdateCompleted` signal sets `imageReleased`, which unloads `imageProbe`. Never release on a timer alone: a hidden window draws nothing, so the wallpaper would stay blank. `pictureKey` holds everything that affects the picture; add any new setting to it, or the change will not show. A change, another window, or a lost scene graph calls `redraw()`, which loads the image again while the last picture stays visible.
- Use `pixelRatio`, never `Screen.devicePixelRatio`: Qt rounds the latter up on Wayland (125% gives 2), and the oversized picture is then scaled a second time. The window's own ratio is right, but QML can only read it since Qt 6.11. On older versions `wallpaperView` smooths that second scaling. Check changes with `./tools/benchmark_quality.py --scale 1.25`.
- `fitBox()` computes the source box. A crop within 2 pixels of the screen size snaps to whole pixels at scale 1, so it is shown pixel-exact.
- Without a GPU (Qt Quick software renderer) or if the shader fails, `fallbackImage` is used: Qt scales while decoding (`decodeSize`). Keep `mipmap: false` there; mipmaps visibly blur at non power-of-two scales.
- Qt refuses to decode images above 256 MiB. `imageProbe` and the preview images then retry with `reducedDecodeSizes`. This works for JPEG; an oversized PNG stays blank, as in Plasma's own wallpaper.
- After editing `lanczos.frag`, rebuild the compiled shader and commit both files (`qsb-qt6` comes with the Qt 6 Shader Tools). Keep `--qsbversion 65`: older Qt 6 releases may reject the newest file format and use the fallback:
  ```bash
  cd contents/ui && qsb-qt6 --qsbversion 65 --glsl "300 es,150" --hlsl 50 --msl 12 -o lanczos.frag.qsb lanczos.frag
  ```

`fallbackImage` is centered, sets `rotation:` and swaps its width/height at 90/270 so `PreserveAspectCrop`/`Stretch` still fill the screen. Selecting a new image (desktop drag-drop, file/path input in `config.qml`, new image in the crop dialog) resets `Rotation` to 0 and both flips to false; opening settings with an existing image never writes `cfg_*`.

## 3. Zero-Flicker Dual-Layer Image Preview

### Problem Solved
Switching an `Image.source` property directly unloads the existing texture buffer in QtQuick, exposing the canvas background (`#141414`) for 50–150ms while decoding the new image. This creates a harsh stroboscopic black flash that causes visual discomfort.

### Architecture & Layer Stacking
Both `config.qml` and `CropDialogWindow.qml` use a **stacked dual-layer image architecture**:

```
┌──────────────────────────────────────────────────────────────┐
│ Viewport Overlay (Crop rectangle, handles, 3x3 grid, masks)  │
├──────────────────────────────────────────────────────────────┤
│ Top Layer: srgbPreviewImage                                  │
│   source: srgbImagePath                                      │
│   visible: useSrgbFix && (srgbImagePath.length > 0)          │
├──────────────────────────────────────────────────────────────┤
│ Base Layer: rawPreviewImage                                  │
│   source: rawImagePath                                       │
│   visible: true (Keeps GPU texture warm; never unloads)      │
└──────────────────────────────────────────────────────────────┘
```

- **Instant Zero-Latency Toggling:** Toggling `useSrgbFix` mutates `srgbPreviewImage.visible` instantaneously (0ms GPU state toggle).
- **Persistent Geometry Anchoring:** All viewport geometry, drag handlers, and dimension labels bind exclusively to `rawPreviewImage.implicitWidth` and `rawPreviewImage.implicitHeight` (via `rotatedImageSize`, which only swaps them for 90/270 rotation).
- **Rotating Wrapper:** Both layers live inside one `previewRotator` item that is centered in the canvas and rotated by `cfg_Rotation`; both layers bind `mirror`/`mirrorVertically` to the flips; its width/height are swapped at 90/270 so the rotated layers still fit. The layer stacking, visibility rules and absence of fades are unchanged.
- **Targeted Loading Indicators:**
  - Full-canvas `loadingOverlay` is shown **only** on the initial cold load of an un-cached image from disk.
  - On-demand background sRGB conversion displays a compact 16×16 `QQC2.BusyIndicator` next to the `sRGB` switch without darkening or obscuring the canvas.

### Design Choice: Rejection of Fade Transitions
- **Decision:** **Fade animations (e.g. `NumberAnimation on opacity`) are intentionally omitted.** Instant layer switching (`visible: true/false`) avoids perceptual lag, eliminates soft ghosting, and keeps GPU redraw overhead at zero.

---

## 4. UI Layout & Responsive Sizing Constraints

To prevent horizontal clipping and ensure all action controls remain accessible across varied window dimensions:

1. **Top Controls Bar Layout:**
   - **Streamlined Design:** The inner `"Wallpaper Control"` heading is omitted from the toolbar to avoid duplicating the window title bar and to eliminate horizontal crowding.
   - **Visual Hierarchy:** The **Crop** group is on the left (aspect ratio dropdown, `Fit Screen`, `Center`, `Reset`), followed by an expanding spacer, with the **Rotate / flip** buttons, which change the image itself, on the right. In `config.qml` the two groups are separate form rows.
2. **Dedicated Color Warning Row:**
   - The wide-gamut / Display P3 warning label uses `wrapMode: Text.WordWrap` and `Layout.fillWidth: true`.
   - Placed in its own dedicated row to prevent displacing canvas elements or action controls.
3. **Unified Destination Action Row:**
   - Crop resolution badge and inline error reporting are aligned on the left.
   - Destination targets (`[ ] Desktop`, `[ ] Lockscreen`, `[ ] Login Screen`) are rendered as checkboxes (untoggled by default to prevent accidental overwrites). The login checkbox doesn't name the backend; it is disabled when `wallpaperBridge.loginBackend` is empty, with a tooltip showing `loginHint` (what the user can do about it) or naming `loginManagerName`.
   - An inline `QQC2.BusyIndicator` provides visual feedback during PolicyKit authentication and file generation.
   - Action buttons (`Cancel` and `Apply`) are grouped on the far right. The `Apply` button dynamically enables only when at least one destination checkbox is selected.
   - `minimumContentWidth` is the width at which every control fits; the host uses it as the window's minimum width. On smaller screens the ratio list shrinks. Text in the action bar must be able to shrink (`Layout.minimumWidth: 0`), or it pushes `Apply` out of the window.

---

## 5. QtQuick Controls 2 Two-Way Binding Rules

### Design Choice: Avoiding Cyclic Binding Collisions
In QtQuick Controls 2 (such as `QQC2.Switch` and `QQC2.CheckBox`), adding `Binding on checked { value: ... }` causes cyclic binding fights where Qt resets `checked` back to its pre-click state before click handlers execute.
- **Enforced Rule:** Always bind `checked: root.useSrgbFix` and update state via `onClicked: { root.useSrgbFix = checked; ... }`.

---

## 6. Safe URL & Special Character Handling

In QML, `Image.source` is a `url` property backed by Qt's `QUrl`.
- **Fragment Delimiter Collision:** In URI syntax, `#` introduces a fragment identifier. Passing an unencoded `#` in a file path causes `QUrl` to truncate the path, causing image loading to fail.
- **Enforced Rule:** All image sources (`cfg_Image` / `rawImagePath`) passed to QML `Image` items are normalized and percent-encoded (`#` $\rightarrow$ `%23`, spaces $\rightarrow$ `%20`, `?` $\rightarrow$ `%3F`, `[` $\rightarrow$ `%5B`, `]` $\rightarrow$ `%5D`).
- **Decoded Display Path (`pathField`):** While internal properties remain percent-encoded `file://` URIs, `pathField` binds its displayed text through `formatDisplayPath()` (with an active `Binding` when unfocused), stripping `file://` and decoding `%xx` sequences via `decodeURIComponent()` so users see a clean filesystem path (e.g., `/path/to/Image [q] (author).png`).
- **Manual Input Sanitization:** When paths are typed or pasted into `pathField` in `config.qml`, `onEditingFinished` compares against the decoded display string and uses `toEncodedFileUrl()` to encode the input back into a valid `file://` URI before assigning to `cfg_Image`.
- **Process Parameter Quoting:** Commands for `Plasma5Support.DataSource` run in a shell, and file names are untrusted. Always build them with `backendCommand()` in `config.qml`, which single-quotes every argument. Double quotes are not enough: `$(...)` in a file name would run as a command.

---

## 7. Responsive Canvas Sizing & Page Scroll Navigation in Settings

In the KDE Plasma Wallpaper Settings dialog (`config.qml`), the interactive crop canvas uses responsive sizing and layout rules:
- **Window-Proportional Canvas Height:** Rather than locking to a fixed height, `canvasHeight` dynamically scales to **75% of `Window.window.height`** for standard landscape images, scaling up to **85% of `Window.window.height`** for portrait/tall images (with a minimum height floor of `Kirigami.Units.gridUnit * 26` ≈ 468px). When maximized or resized, wide images expand with the window without being constrained by an artificially short canvas.
- **Full Vertical Expansion:** `canvasFrame` sets `Layout.fillHeight: true` and `Layout.minimumHeight: root.canvasHeight` so it utilizes all remaining vertical space in tall windows.
- **Native Page Scrolling:** Plasma's `SimpleKCM` (`Kirigami.ScrollablePage`) automatically manages vertical scrolling when form controls and the canvas exceed the viewport height.
- **Scroll-Trapping Prevention:** `masterInteractionArea` has no wheel handler, so wheel events reach the page. Never scroll the page from the canvas: Kirigami applies the user's scroll settings and handles Wayland's small pixel deltas, so doing it by hand makes the canvas scroll at a different speed.

### Crop Box Interaction
`contents/ui/cropbox.js` (`.pragma library`) holds the interaction logic shared by `config.qml` and `CropDialogWindow.qml`:
- `zoneAt()` finds what is under the mouse: four corners, four whole edges, or the inside, which moves the box. Corners win over edges, and the areas reach at most a quarter into the box so a small box can still be moved.
- `resizeCrop()` always works from the geometry at the start of the drag. With a locked ratio, an edge grows the two perpendicular sides evenly, and a corner follows the mouse along the box's diagonal.
- Holding `Ctrl` resizes around the center. It is read on every mouse move, so it can be pressed or released mid-drag. Growing stops where the first side meets the image border.


