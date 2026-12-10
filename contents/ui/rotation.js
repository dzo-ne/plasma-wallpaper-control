/*
    SPDX-FileCopyrightText: 2026 DZO <dragozeroone@hotmail.com>
    SPDX-License-Identifier: GPL-3.0-or-later
*/

// Rotation helpers shared by the desktop renderer, the settings page and the crop dialog.
// Rotation is expressed in degrees clockwise (0, 90, 180, 270). Crop rectangles are
// normalized {x, y, width, height} values relative to the image AS DISPLAYED AFTER ROTATION.

.pragma library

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

// Projects a normalized crop rectangle onto the image after it is additionally rotated
// clockwise by deltaDegrees (negative values rotate anticlockwise).
function projectCrop(crop, deltaDegrees) {
    const x = crop.x, y = crop.y, w = crop.width, h = crop.height;
    switch (normalizeRotation(deltaDegrees)) {
    case 90:
        return { x: 1 - y - h, y: x, width: h, height: w };
    case 180:
        return { x: 1 - x - w, y: 1 - y - h, width: w, height: h };
    case 270:
        return { x: y, y: 1 - x - w, width: h, height: w };
    default:
        return { x: x, y: y, width: w, height: h };
    }
}

// Converts a crop relative to the rotated (displayed) image to a crop relative to the
// raw, unrotated file by applying the inverse rotation.
function cropToRaw(crop, rot) {
    return projectCrop(crop, 360 - normalizeRotation(rot));
}

// Rotates the crop box by deltaDegrees together with the image, as the rotate buttons do.
// imgW/imgH is the pixel size of the image as displayed BEFORE this rotation.
// 180 degrees is the exact projection (see projectCrop). On a quarter turn the box's centre is
// projected, then the box is rebuilt around it with roughly the same pixel area and the same
// aspect as before: targetAspect (width / height in pixels) when a ratio is locked, otherwise
// (targetAspect = 0, free mode) the box's own pixel aspect before the rotation. If it does not
// fit it shrinks (keeping the aspect) and is shifted minimally to stay inside the image.
// It is never moved to the image centre or refitted to the maximum size.
function rotateCrop(crop, deltaDegrees, imgW, imgH, targetAspect) {
    const delta = normalizeRotation(deltaDegrees);
    const projected = projectCrop(crop, delta);
    if (delta === 0 || delta === 180 || !(imgW > 0) || !(imgH > 0)) {
        return projected;
    }

    const size = rotatedSize(imgW, imgH, delta);
    const cx = (projected.x + projected.width / 2) * size.width;
    const cy = (projected.y + projected.height / 2) * size.height;
    const area = projected.width * size.width * projected.height * size.height;
    const aspect = targetAspect > 0 ? targetAspect : (crop.width * imgW) / (crop.height * imgH);
    if (!(aspect > 0) || !(area > 0)) {
        return projected;
    }

    let newW = Math.sqrt(area * aspect);
    let newH = newW / aspect;
    const shrink = Math.min(1, size.width / newW, size.height / newH);
    newW *= shrink;
    newH *= shrink;

    const left = Math.max(0, Math.min(size.width - newW, cx - newW / 2));
    const top = Math.max(0, Math.min(size.height - newH, cy - newH / 2));
    return { x: left / size.width, y: top / size.height, width: newW / size.width, height: newH / size.height };
}
