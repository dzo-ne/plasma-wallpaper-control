/*
    SPDX-FileCopyrightText: 2026 DZO <dragozeroone@hotmail.com>
    SPDX-License-Identifier: GPL-3.0-or-later
*/

// Crop box interaction shared by the settings page and the crop dialog. Crop rectangles are
// normalized {x, y, width, height} values relative to the image as displayed.

.pragma library

// Smallest crop box side in displayed pixels
const minimumSize = 24;

function clamp(value, low, high) {
    return Math.max(low, Math.min(high, value));
}

// Zooms the box by a wheel step (angleDelta, 120 per notch; up shrinks the box) around the normalized
// point px, py, which keeps its place in the box. Keeps the box's aspect. dispW/dispH is the displayed
// image size.
function zoomCrop(crop, angleDelta, px, py, dispW, dispH) {
    if (!(dispW > 0 && dispH > 0 && crop.width > 0 && crop.height > 0)) {
        return crop;
    }
    const largest = Math.min(1 / crop.width, 1 / crop.height);
    const smallest = Math.min(1, Math.max(minimumSize / (crop.width * dispW), minimumSize / (crop.height * dispH)));
    const factor = clamp(Math.pow(0.94, angleDelta / 120), smallest, Math.max(smallest, largest));
    const width = Math.min(1, crop.width * factor), height = Math.min(1, crop.height * factor);
    const fx = clamp((px - crop.x) / crop.width, 0, 1), fy = clamp((py - crop.y) / crop.height, 0, 1);
    return {
        x: clamp(crop.x + fx * (crop.width - width), 0, 1 - width),
        y: clamp(crop.y + fy * (crop.height - height), 0, 1 - height),
        width: width,
        height: height
    };
}
