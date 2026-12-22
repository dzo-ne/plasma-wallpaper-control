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

// Which part of the box (displayed pixels) is at mx, my: "TL", "T", "TR", "R", "BR", "B", "BL", "L",
// "DRAG" (inside) or "NONE". Corners win over edges. The areas reach at most a quarter into the box, so
// the middle of a small box still moves it.
function zoneAt(mx, my, x, y, width, height, cornerReach, edgeReach) {
    function side(pos, start, size, reach) {
        const inner = Math.min(reach, size / 4);
        if (pos >= start - reach && pos <= start + inner) return -1;
        if (pos >= start + size - inner && pos <= start + size + reach) return 1;
        return 0;
    }
    const cx = side(mx, x, width, cornerReach), cy = side(my, y, height, cornerReach);
    if (cx !== 0 && cy !== 0) {
        return (cy < 0 ? "T" : "B") + (cx < 0 ? "L" : "R");
    }
    if (my >= y && my <= y + height) {
        const ex = side(mx, x, width, edgeReach);
        if (ex !== 0) return ex < 0 ? "L" : "R";
    }
    if (mx >= x && mx <= x + width) {
        const ey = side(my, y, height, edgeReach);
        if (ey !== 0) return ey < 0 ? "T" : "B";
    }
    return mx >= x && mx <= x + width && my >= y && my <= y + height ? "DRAG" : "NONE";
}

function cursorFor(zone) {
    switch (zone) {
        case "TL": case "BR": return Qt.SizeFDiagCursor;
        case "TR": case "BL": return Qt.SizeBDiagCursor;
        case "L": case "R": return Qt.SizeHorCursor;
        case "T": case "B": return Qt.SizeVerCursor;
        case "DRAG": return Qt.SizeAllCursor;
        default: return Qt.ArrowCursor;
    }
}

// Resizes the box by dragging a zone (see zoneAt) by dx, dy displayed pixels from where the drag started.
// ratio > 0 locks width / height: an edge then grows the two perpendicular sides evenly, and a corner
// follows the mouse along the box's diagonal. fromCenter keeps the centre in place instead of the
// opposite side. Growing stops where the first side meets the image border.
function resizeCrop(start, zone, dx, dy, ratio, fromCenter, dispW, dispH) {
    const sx = zone.indexOf("L") >= 0 ? -1 : (zone.indexOf("R") >= 0 ? 1 : 0);
    const sy = zone.indexOf("T") >= 0 ? -1 : (zone.indexOf("B") >= 0 ? 1 : 0);
    if (!(dispW > 0 && dispH > 0) || (sx === 0 && sy === 0)) {
        return start;
    }

    // Largest size along one axis that keeps the fixed point (centre or opposite side) in place
    function room(pos, size, s) {
        if (fromCenter || s === 0) return 2 * Math.min(pos + size / 2, 1 - pos - size / 2);
        return s > 0 ? 1 - pos : pos + size;
    }
    const roomW = room(start.x, start.width, sx) * dispW, roomH = room(start.y, start.height, sy) * dispH;
    const w0 = start.width * dispW, h0 = start.height * dispH;
    const speed = fromCenter ? 2 : 1;
    const growW = sx * dx * speed, growH = sy * dy * speed;

    let width = start.width, height = start.height;
    if (ratio > 0) {
        let w;
        if (sy === 0) {
            w = w0 + growW;
        } else if (sx === 0) {
            w = (h0 + growH) * ratio;
        } else {
            w = w0 + ratio * (growW * ratio + growH) / (ratio * ratio + 1);
        }
        const largest = Math.min(roomW, roomH * ratio);
        w = clamp(w, Math.min(largest, minimumSize * Math.max(1, ratio)), largest);
        width = w / dispW;
        height = w / ratio / dispH;
    } else {
        if (sx !== 0) width = clamp(w0 + growW, Math.min(roomW, minimumSize), roomW) / dispW;
        if (sy !== 0) height = clamp(h0 + growH, Math.min(roomH, minimumSize), roomH) / dispH;
    }

    function place(pos, oldSize, newSize, s) {
        if (newSize === oldSize) return pos;
        const moved = fromCenter || s === 0 ? pos + (oldSize - newSize) / 2 : (s > 0 ? pos : pos + oldSize - newSize);
        return clamp(moved, 0, 1 - newSize);
    }
    return {
        x: place(start.x, start.width, width, sx),
        y: place(start.y, start.height, height, sy),
        width: width,
        height: height
    };
}
