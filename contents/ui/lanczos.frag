#version 440
// SPDX-FileCopyrightText: 2026 DZO <dragozeroone@hotmail.com>
// SPDX-License-Identifier: GPL-3.0-or-later
//
// Lanczos-3 resampling of a crop of the full-size image to exact device pixels, with rotation and flips.
// At a scale of 1 on whole pixels the output equals the source pixels exactly.
// Rebuild lanczos.frag.qsb after editing (see docs/FRONTEND.md).

layout(location = 0) in vec2 qt_TexCoord0;
layout(location = 0) out vec4 fragColor;
layout(std140, binding = 0) uniform buf {
    mat4 qt_Matrix;
    float qt_Opacity;
    float turn;    // clockwise quarter turns, 0 to 3
    vec4 box;      // crop in the raw image: x, y, width, height, normalized
    vec2 outSize;  // output size in device pixels
    vec2 flip;     // 1.0 = mirrored on that axis of the raw image
};
layout(binding = 1) uniform sampler2D src;

float lanczos3(float x)
{
    x = abs(x);
    if (x < 1e-4) {
        return 1.0;
    }
    if (x >= 3.0) {
        return 0.0;
    }
    float p = 3.14159265359 * x;
    return 3.0 * sin(p) * sin(p / 3.0) / (p * p);
}

void main()
{
    // Center of this output pixel, mapped back through the rotation and then the flips
    vec2 t = (floor(qt_TexCoord0 * outSize) + 0.5) / outSize;
    vec2 size = outSize;
    if (turn > 2.5) {
        t = vec2(1.0 - t.y, t.x);
        size = size.yx;
    } else if (turn > 1.5) {
        t = 1.0 - t;
    } else if (turn > 0.5) {
        t = vec2(t.y, 1.0 - t.x);
        size = size.yx;
    }
    t = mix(t, 1.0 - t, flip);

    ivec2 last = textureSize(src, 0) - 1;
    vec2 srcSize = vec2(last + 1);
    vec2 center = (box.xy + t * box.zw) * srcSize;
    vec2 scale = max(box.zw * srcSize / size, vec2(1.0)); // widen the filter only when downscaling
    ivec2 from = max(ivec2(floor(center - 3.0 * scale)), ivec2(0));
    ivec2 to = min(ivec2(ceil(center + 3.0 * scale)), last);

    vec4 sum = vec4(0.0);
    float weights = 0.0;
    for (int y = from.y; y <= to.y; ++y) {
        float wy = lanczos3((float(y) + 0.5 - center.y) / scale.y);
        if (wy == 0.0) {
            continue;
        }
        for (int x = from.x; x <= to.x; ++x) {
            float w = wy * lanczos3((float(x) + 0.5 - center.x) / scale.x);
            sum += w * texelFetch(src, ivec2(x, y), 0);
            weights += w;
        }
    }
    vec4 color = clamp(sum / weights, 0.0, 1.0);
    color.rgb = min(color.rgb, color.a); // keep premultiplied alpha valid
    fragColor = color * qt_Opacity;
}
