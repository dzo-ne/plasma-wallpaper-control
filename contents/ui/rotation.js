/*
    SPDX-FileCopyrightText: 2026 DZO <dragozeroone@hotmail.com>
    SPDX-License-Identifier: GPL-3.0-or-later
*/

// Rotation helpers shared by the desktop renderer, the settings page and the crop dialog.
// Rotation is expressed in degrees clockwise (0, 90, 180, 270). Crop rectangles are
// normalized {x, y, width, height} values relative to the image AS DISPLAYED AFTER ROTATION.

.pragma library

// Qt refuses to decode images above 256 MiB (4 bytes per pixel). Image.sourceSize values to retry with, in
// order. One dimension at a time (0 = follow the aspect), for panoramas, landscape, portrait and nearly square images.
const reducedDecodeSizes = [Qt.size(16000, 0), Qt.size(0, 16000), Qt.size(8000, 0), Qt.size(0, 8000),
                            Qt.size(6000, 0), Qt.size(0, 6000)];

// Normalizes any number of degrees to one of 0, 90, 180, 270 (clockwise).
function normalizeRotation(rot) {
    const n = Math.round(Number(rot) / 90);
    if (!isFinite(n)) {
        return 0;
    }
    return ((n % 4) + 4) % 4 * 90;
}

// Size of an iw x ih image after rotating it by rot degrees.
function rotatedSize(iw, ih, rot) {
    const r = normalizeRotation(rot);
    return (r === 90 || r === 270) ? { width: ih, height: iw } : { width: iw, height: ih };
}

// The results below are kept at or above 0: rounding can otherwise give tiny negative positions.

// Projects a normalized crop rectangle onto the image after it is additionally rotated
// clockwise by deltaDegrees (negative values rotate anticlockwise).
function projectCrop(crop, deltaDegrees) {
    const x = crop.x, y = crop.y, w = crop.width, h = crop.height;
    switch (normalizeRotation(deltaDegrees)) {
    case 90:
        return { x: Math.max(0, 1 - y - h), y: x, width: h, height: w };
    case 180:
        return { x: Math.max(0, 1 - x - w), y: Math.max(0, 1 - y - h), width: w, height: h };
    case 270:
        return { x: y, y: Math.max(0, 1 - x - w), width: h, height: w };
    default:
        return { x: x, y: y, width: w, height: h };
    }
}

// Mirrors a normalized crop rectangle together with its image.
function flipCrop(crop, horizontal, vertical) {
    return {
        x: horizontal ? Math.max(0, 1 - crop.x - crop.width) : crop.x,
        y: vertical ? Math.max(0, 1 - crop.y - crop.height) : crop.y,
        width: crop.width,
        height: crop.height
    };
}

// The flip flags mirror the raw file BEFORE rotation. Returns the new flags after mirroring the
// image as displayed: on a quarter turn, the displayed horizontal axis is the file's vertical one.
function toggleFlip(flipH, flipV, rot, displayedHorizontally) {
    const r = normalizeRotation(rot);
    const fileHorizontally = (r === 90 || r === 270) ? !displayedHorizontally : displayedHorizontally;
    return fileHorizontally ? { horizontal: !flipH, vertical: flipV } : { horizontal: flipH, vertical: !flipV };
}

// Converts a crop relative to the displayed (flipped, then rotated) image to a crop relative to
// the raw file by applying the inverse rotation and then the inverse flip.
function cropToRaw(crop, rot, flipH, flipV) {
    return flipCrop(projectCrop(crop, 360 - normalizeRotation(rot)), flipH, flipV);
}

// Rotates the crop box by deltaDegrees together with the image, as the rotate buttons do.
// imgW/imgH is the pixel size of the image as displayed BEFORE this rotation.
// 180 degrees is the exact projection (see projectCrop). On a quarter turn the box keeps its aspect
// (targetAspect, width / height in pixels, when a ratio is locked; otherwise, targetAspect = 0 for
// free mode, the box's own pixel aspect before the rotation) and grows to the largest size that fits
// the rotated image, which is usually the full width. It is placed around the projected centre and
// shifted minimally to stay inside the image.
function rotateCrop(crop, deltaDegrees, imgW, imgH, targetAspect) {
    const delta = normalizeRotation(deltaDegrees);
    const projected = projectCrop(crop, delta);
    if (delta === 0 || delta === 180 || !(imgW > 0) || !(imgH > 0)) {
        return projected;
    }

    const size = rotatedSize(imgW, imgH, delta);
    const cx = (projected.x + projected.width / 2) * size.width;
    const cy = (projected.y + projected.height / 2) * size.height;
    const aspect = targetAspect > 0 ? targetAspect : (crop.width * imgW) / (crop.height * imgH);
    if (!(aspect > 0)) {
        return projected;
    }

    // Largest box with this aspect that fits the rotated image (full width unless that is too tall)
    let newW = size.width;
    let newH = newW / aspect;
    if (newH > size.height) {
        newH = size.height;
        newW = newH * aspect;
    }

    const left = Math.max(0, Math.min(size.width - newW, cx - newW / 2));
    const top = Math.max(0, Math.min(size.height - newH, cy - newH / 2));
    return { x: left / size.width, y: top / size.height, width: newW / size.width, height: newH / size.height };
}

// Source box (normalized, raw image) that fills an outW x outH pixel output: the crop itself when stretching,
// otherwise its largest centred part with the output's aspect. A box within 2 pixels of the output size
// snaps to whole pixels at a scale of exactly 1, so every image pixel is shown unchanged.
function fitBox(rawCrop, imgW, imgH, outW, outH, stretch) {
    if (!(imgW > 0 && imgH > 0 && outW > 0 && outH > 0)) {
        return Qt.rect(0, 0, 1, 1);
    }
    let x = rawCrop.x * imgW, y = rawCrop.y * imgH, w = rawCrop.width * imgW, h = rawCrop.height * imgH;
    if (!stretch) {
        const scale = Math.min(w / outW, h / outH);
        x += (w - outW * scale) / 2;
        y += (h - outH * scale) / 2;
        w = outW * scale;
        h = outH * scale;
    }
    if (Math.abs(w - outW) < 2 && Math.abs(h - outH) < 2 && outW <= imgW && outH <= imgH) {
        x = Math.max(0, Math.min(imgW - outW, Math.round(x + (w - outW) / 2)));
        y = Math.max(0, Math.min(imgH - outH, Math.round(y + (h - outH) / 2)));
        w = outW;
        h = outH;
    }
    return Qt.rect(x / imgW, y / imgH, w / imgW, h / imgH);
}
