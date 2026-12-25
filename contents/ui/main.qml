/*
    SPDX-FileCopyrightText: 2026 DZO <dragozeroone@hotmail.com>
    SPDX-License-Identifier: GPL-3.0-or-later
*/

import QtQuick
import org.kde.plasma.plasmoid
import org.kde.kirigami as Kirigami
import "rotation.js" as Rotation

WallpaperItem {
    id: root

    // Notify Plasma session startup that wallpaper is ready/loading
    Component.onCompleted: {
        root.loading = true;
    }

    // Support drag and drop image URLs directly onto desktop
    onOpenUrlRequested: (url) => {
        if (url && url.toString().length > 0 && root.configuration) {
            root.configuration.Image = url.toString();
            // Reset crop coordinates to full frame on newly dropped image
            root.configuration.CropX = 0.0;
            root.configuration.CropY = 0.0;
            root.configuration.CropWidth = 1.0;
            root.configuration.CropHeight = 1.0;
            // A new image starts unrotated and unflipped
            root.configuration.Rotation = 0;
            root.configuration.FlipHorizontal = false;
            root.configuration.FlipVertical = false;
            root.configuration.writeConfig();
        }
    }

    // Fallback background color matte
    Rectangle {
        id: bgMatte
        anchors.fill: parent
        color: root.configuration?.Color ? root.configuration.Color : "#000000"

        Behavior on color {
            ColorAnimation {
                duration: Kirigami.Units.longDuration
            }
        }
    }

    // Image rotation in degrees clockwise (0, 90, 180, 270)
    readonly property int imageRotation: Rotation.normalizeRotation(root.configuration?.Rotation ?? 0)
    readonly property bool quarterTurn: imageRotation === 90 || imageRotation === 270
    // Mirroring of the raw image, applied before the rotation
    readonly property bool flipHorizontal: root.configuration?.FlipHorizontal ?? false
    readonly property bool flipVertical: root.configuration?.FlipVertical ?? false
    // 1 = PreserveAspectCrop (default, prevents distortion), 2 = Stretch
    readonly property bool stretch: root.configuration?.FillMode === 2

    // Device pixels per logical pixel. Screen.devicePixelRatio is rounded up on Wayland (125% gives 2), only the
    // window knows the real ratio, and QML can read it since Qt 6.11.
    readonly property bool exactPixelRatio: root.Window.window?.devicePixelRatio > 0
    readonly property real pixelRatio: exactPixelRatio ? root.Window.window.devicePixelRatio : Screen.devicePixelRatio

    // Normalized crop mapped onto the raw (unrotated, unflipped) source image
    readonly property rect rawCrop: {
        const rawCropX = root.configuration?.CropX ?? 0.0;
        const rawCropY = root.configuration?.CropY ?? 0.0;
        const rawCropW = root.configuration?.CropWidth ?? 1.0;
        const rawCropH = root.configuration?.CropHeight ?? 1.0;

        // Clamp normalized parameters (relative to the rotated image) to [0, 1]
        const u = Math.max(0.0, Math.min(1.0, rawCropX));
        const v = Math.max(0.0, Math.min(1.0, rawCropY));
        const wn = Math.max(0.001, Math.min(1.0 - u, rawCropW));
        const hn = Math.max(0.001, Math.min(1.0 - v, rawCropH));

        const raw = Rotation.cropToRaw({ x: u, y: v, width: wn, height: hn }, imageRotation, flipHorizontal, flipVertical);
        return Qt.rect(raw.x, raw.y, raw.width, raw.height);
    }

    // The Lanczos shader needs a GPU. The software renderer (or a failed shader) uses fallbackImage.
    readonly property bool useShader: GraphicsInfo.api !== GraphicsInfo.Software && scaledImage.status !== ShaderEffect.Error

    // The full image is only needed while drawing. Once wallpaperView holds the finished picture, the image is
    // released to free its memory, and loaded again when something that affects the picture changes.
    property bool imageReleased: false
    property bool hasPicture: false
    readonly property string pictureKey: JSON.stringify([root.configuration?.Image ?? "", rawCrop.x, rawCrop.y, rawCrop.width,
        rawCrop.height, imageRotation, flipHorizontal, flipVertical, stretch, scaledImage.outSize.width, scaledImage.outSize.height])
    onPictureKeyChanged: redraw()

    function redraw() {
        releaseTimer.stop();
        wallpaperView.capturing = false;
        imageReleased = false;
        if (imageProbe.status === Image.Ready) {
            releaseTimer.start();
        }
    }

    // Waits for changes to settle (Apply writes several settings, resizing sends many sizes)
    Timer {
        id: releaseTimer
        interval: 1000
        onTriggered: {
            if (root.useShader && imageProbe.status === Image.Ready && wallpaperView.visible) {
                wallpaperView.capturing = true;
                wallpaperView.scheduleUpdate();
            }
        }
    }

    // The finished picture lives on the GPU only: draw it again if the GPU state is lost or the window changes
    Connections {
        target: root.Window.window
        function onSceneGraphInvalidated() {
            root.redraw();
        }
    }
    Window.onWindowChanged: redraw()

    // Invisible Image holding the whole image at full size: the source of scaledImage, and the way to know
    // the original pixel dimensions. (Setting sourceClipRect on an Image mutates its implicitWidth/Height.)
    Image {
        id: imageProbe
        source: (root.configuration?.Image && !root.imageReleased) ? root.configuration.Image : ""
        visible: false
        asynchronous: true
        cache: true

        property int decodeRetries: 0
        onSourceChanged: {
            decodeRetries = 0;
            sourceSize = undefined;
        }
        onStatusChanged: {
            if (status === Image.Error && decodeRetries < Rotation.reducedDecodeSizes.length) {
                sourceSize = Rotation.reducedDecodeSizes[decodeRetries++]; // may be too large for Qt
            } else if (status === Image.Ready || status === Image.Error) {
                root.hasPicture = status === Image.Ready;
                root.loading = false;
                releaseTimer.restart();
            } else if (status === Image.Null && !root.imageReleased) {
                root.hasPicture = false; // no image is set
            }
        }
    }

    // Scales the crop to exact device pixels with a Lanczos filter. Shown through wallpaperView.
    ShaderEffect {
        id: scaledImage
        anchors.fill: parent

        // Uniforms of lanczos.frag
        readonly property var src: imageProbe
        readonly property real turn: root.imageRotation / 90
        readonly property point flip: Qt.point(root.flipHorizontal ? 1 : 0, root.flipVertical ? 1 : 0)
        readonly property size outSize: Qt.size(Math.max(1, Math.round(width * root.pixelRatio)),
                                                Math.max(1, Math.round(height * root.pixelRatio)))
        readonly property rect box: Rotation.fitBox(root.rawCrop, imageProbe.implicitWidth, imageProbe.implicitHeight,
                                                    root.quarterTurn ? outSize.height : outSize.width,
                                                    root.quarterTurn ? outSize.width : outSize.height,
                                                    root.stretch)
        fragmentShader: "lanczos.frag.qsb"

        visible: false
    }

    // Wallpaper renderer: caches the scaled picture, so the filter runs only when the image, crop or size changes,
    // not on every frame. Keeps showing the last picture while the image is released or being loaded.
    ShaderEffectSource {
        id: wallpaperView
        anchors.fill: parent
        sourceItem: scaledImage
        textureSize: scaledImage.outSize
        smooth: !root.exactPixelRatio // the picture may be larger than the screen then, so scale it down smoothly
        live: imageProbe.status === Image.Ready

        // Set while waiting for the final update. Never release the image before the GPU has drawn it.
        property bool capturing: false
        onScheduledUpdateCompleted: {
            if (capturing && imageProbe.status === Image.Ready) {
                capturing = false;
                root.imageReleased = true;
            }
        }

        visible: root.useShader && root.hasPicture && width > 0 && height > 0

        // Smooth fade-in transition when switching wallpapers
        opacity: visible ? 1.0 : 0.0
        Behavior on opacity {
            NumberAnimation {
                duration: Kirigami.Units.longDuration
                easing.type: Easing.InOutQuad
            }
        }
    }

    // Fallback without a GPU: Qt scales the image while decoding it
    Image {
        id: fallbackImage

        // Centered and rotated around its center. At 90/270 degrees width and height are swapped
        // so the rotated item still covers the whole screen.
        anchors.centerIn: parent
        width: root.quarterTurn ? parent.height : parent.width
        height: root.quarterTurn ? parent.width : parent.height
        rotation: root.imageRotation
        // Mirroring happens inside the item, so before the rotation above
        mirror: root.flipHorizontal
        mirrorVertically: root.flipVertical
        // Wait for the decode size, so the image is not decoded at full size first
        source: (!root.useShader && decodeSize.width > 0) ? imageProbe.source : ""
        asynchronous: true
        cache: true
        smooth: true
        // No mipmaps: they blur the image at non power-of-two scales. decodeSize does the downscaling.
        mipmap: false

        fillMode: root.stretch ? Image.Stretch : Image.PreserveAspectCrop

        // Size to decode the whole image at so that the crop covers the item in device pixels.
        // Never larger than the original. Empty until the probe and the item have a size.
        readonly property size decodeSize: {
            const origW = imageProbe.implicitWidth;
            const origH = imageProbe.implicitHeight;
            if (imageProbe.status !== Image.Ready || !(origW > 0 && origH > 0 && width > 0 && height > 0)) {
                return Qt.size(0, 0);
            }
            const scale = Math.min(1.0, Math.max(width * root.pixelRatio / (root.rawCrop.width * origW),
                                                 height * root.pixelRatio / (root.rawCrop.height * origH)));
            return Qt.size(Math.max(1, Math.round(origW * scale)), Math.max(1, Math.round(origH * scale)));
        }
        sourceSize: decodeSize

        // Pixel crop coordinates, relative to the decoded (scaled) image
        sourceClipRect: Qt.rect(Math.round(root.rawCrop.x * decodeSize.width),
                                Math.round(root.rawCrop.y * decodeSize.height),
                                Math.round(root.rawCrop.width * decodeSize.width),
                                Math.round(root.rawCrop.height * decodeSize.height))

        // Smooth fade-in transition when switching wallpapers
        opacity: (status === Image.Ready && imageProbe.status === Image.Ready) ? 1.0 : 0.0
        Behavior on opacity {
            NumberAnimation {
                duration: Kirigami.Units.longDuration
                easing.type: Easing.InOutQuad
            }
        }
    }
}
