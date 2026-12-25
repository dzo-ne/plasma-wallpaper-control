# Image Quality Compared with Plasma's Default Wallpaper

An image larger than the screen has to be scaled down, and the method decides how much fine detail survives.

- **Plasma's default wallpaper** lets Qt shrink the image while loading it. This is fast and light on memory, but the result depends on the format and size. JPEGs suffer most, because Qt uses a JPEG decoding shortcut.
- **Wallpaper Control** loads the full image and scales the selected crop once, on the GPU, to the screen's exact pixels with a Lanczos-3 filter.

## Results

Fine detail kept on a 1920×1080 screen. 100% is ideal; well above 100% means jagged edges.

| Image size vs. screen | Plasma default, JPEG | Plasma default, PNG | Wallpaper Control, JPEG and PNG |
|---|---|---|---|
| 1.33× (2560×1440) | 105% | 89% | **100%** |
| 1.5× (2880×1620) | 78% | 92% | **100%** |
| 2× (3840×2160) | 99% | 99% | **100%** |
| 3× (5760×3240) | 78% | 96% | **100%** |
| 4× (7680×4320) | 95% | 95% | **100%** |

The biggest gains are with large JPEGs. At 2× and 4× the difference is hard to see. A crop within 2 pixels of the screen's resolution is shown pixel-exact, without any scaling.

Display scaling of 125% and 150% gives the same results with Qt 6.11 or newer. Older Qt versions don't tell the plugin the exact scale, so it keeps about 95% there, and about 80% when the image already matches the screen. Scales of 100% and 200% are not affected.

## Resource Use

- **While in use:** the same as Plasma's default. Both keep a screen-sized picture in video memory (about 8 MB at 1920×1080) and draw it on the GPU. The filter does not run again until the image, crop, rotation, flip or screen size changes.
- **While loading:** higher for about a second, because the full image is loaded for the filter: about 32 MB of video memory for a 4K image and 133 MB for an 8K one. It is then released, although some graphics drivers keep the freed memory reserved for reuse.
- **Without a GPU:** the plugin scales while loading instead, much like Plasma's default, so there is no quality gain.

## Method

Measured with Wallpaper Control 1.3.0 (display scaling: 1.3.2) on Plasma 6.8 and Qt 6.12, using generated images with noise, thin lines and text. Both wallpapers are rendered on the GPU and captured. "Detail" is the strength of pixel-to-pixel differences compared with a floating-point Lanczos downscale made in Pillow. That is the same type of filter this plugin uses, so 100% means the filter is applied accurately, not that no other method could look better.

To run the comparison yourself (about 15 seconds):

```bash
./tools/benchmark_quality.py
```

It needs Plasma 6 on Wayland, PyQt6 and Pillow. Everything runs in an invisible KWin session with its own empty configuration, so your desktop and settings are neither read nor changed. Use `--size 2560x1440` to test another screen size, `--scale 1.25` for display scaling, and `--keep DIR` to keep the images. The output also includes PSNR, which measures how close the pixels are to the ideal. Results can differ slightly with other Qt, Plasma and Pillow versions.

See [Scaling Quality](FRONTEND.md#scaling-quality) for the implementation.
