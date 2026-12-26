"""Real FFmpeg visual transitions and music-beat effects for Technical Accent - CineSync AI.

All transitions combine genuine FFmpeg pixel/geometry transforms (animated scale+crop zoom,
directional/Gaussian blur ramps, rotation spins, flashes) with xfade blending so that every
transition creates clearly visible blended or transformed frames — never disguised hard cuts.
"""

from __future__ import annotations

from typing import Dict, List, Tuple


# Maps canonical transition IDs to FFmpeg xfade transition names.
XFADE_MAP: Dict[str, str] = {
    "cross_dissolve": "fade",
    "smooth_fade": "fadeslow",
    "dip_to_black": "fadeblack",
    "fade_to_white": "fadewhite",
    "cinematic_blur": "hblur",
    "zoom_in": "fade",
    "tunnel_zoom": "circleopen",
    "zoom_out": "fade",
    "slide_left": "smoothleft",
    "slide_right": "smoothright",
    "spin": "fade",
    "whip_pan": "slideleft",
    "motion_blur": "hblur",
    # Legacy aliases for backwards compatibility
    "fade": "fade",
    "dissolve": "fade",
    "fadeblack": "fadeblack",
    "fadewhite": "fadewhite",
    "smoothleft": "smoothleft",
    "smoothright": "smoothright",
    "circleopen": "circleopen",
    "cut": "cut",
}


def get_xfade_name(transition_id: str) -> str:
    """Return FFmpeg xfade transition name for canonical transition_id."""
    from .cinema import TRANSITIONS
    name = TRANSITIONS.get(transition_id,XFADE_MAP.get(transition_id,"fade"))
    if transition_id in ("white_dip","black_fade"):
        y=235 if transition_id=="white_dip" else 16
        return (f"custom:expr='if(eq(PLANE,0),{y},128)*(1-pow(abs(2*P-1),2))"
                "+A*pow(max(0,2*P-1),2)+B*pow(max(0,1-2*P),2)'")
    if name in ("fadeblack", "fadewhite"):
        # Built-in fades reach the solid colour early. P counts down from 1.
        luma = 16 if name == "fadeblack" else 235
        return (f"custom:expr='if(eq(PLANE,0),{luma},128)*(1-abs(2*P-1))"
                "+A*max(0,2*P-1)+B*max(0,1-2*P)'")
    return name


def transition_filters(kind: str, total: float, duration: float, width: int,
                       height: int, intensity: float, fps: int, incoming: bool) -> List[str]:
    """Shape both sides of a centered overlap before the final xfade."""
    start = 0 if incoming else total - duration
    k = 0.2 + 0.8 * intensity
    phase = f"clip((t-{start:.7f})/{duration:.7f},0,1)"
    pulse = f"pow(sin(PI*{phase}),2)"
    active = f"gt({pulse},0.02)"
    chain = []

    if kind in ("zoom_in", "zoom_out", "cross_zoom", "tunnel_zoom", "spin"):
        amount = {"zoom_in": .85, "zoom_out": .85, "cross_zoom": 1.25,
                  "spin": 1.8, "tunnel_zoom": 2.6}[kind]
        envelope = pulse
        if kind in ("zoom_in", "zoom_out"):
            if incoming == (kind == "zoom_in"):
                return []
            envelope = f"pow({('1-' if incoming else '')}{phase},1.6)"
        if kind == "spin":
            angle = (-.85 if incoming else .85) * k
            chain.append(f"rotate=a='{angle}*{pulse}':bilinear=1")
            amount = max(amount, .86 * max(width/height, height/width))
        zoom = envelope.replace("(t-", "(it-")
        chain.append(f"zoompan=z='1+{amount*k:.5f}*{zoom}':x='(iw-iw/zoom)/2':"
                     f"y='(ih-ih/zoom)/2':d=1:s={width}x{height}:fps={fps}")

    if kind in ("radial_blur", "tunnel_zoom", "cross_zoom"):
        # Integrate samples along rays from the optical centre.
        reach = {"radial_blur": .32, "tunnel_zoom": .24, "cross_zoom": .12}[kind]
        strength = pulse.replace("(t-", "(T-")
        samples = ["lum(X,Y)"]
        for i in range(1, 8):
            f = f"{reach*k*i/7:.5f}*{strength}"
            samples.append(f"lum(X+(W/2-X)*{f},Y+(H/2-Y)*{f})")
        chain.append(f"geq=lum='({'+'.join(samples)})/8':cb='cb(X,Y)':cr='cr(X,Y)':enable='{active}'")
    elif kind in ("film_burn", "light_leak"):
        pos = phase.replace("(t-", "(T-")
        energy = pulse.replace("(t-", "(T-")
        if kind == "film_burn":
            edge = f"abs(X/W-{pos}+.08*sin(Y/H*12+{pos}*7)+.04*cos(X/W*20))"
            mask = f"clip((1.35-1.8*{edge})*{energy}*{1.45*k},0,1)"
        else:
            mask = f"{energy}*{k}*exp(-5*pow(X/W-1.6*{pos}+.3+.25*Y/H,2))"
        layers = []
        for channel, target in zip(("lum","cb","cr"), (235, 80, 166)):
            value = f"{channel}(X,Y)"
            layers.append(f"{channel}='{value}+({target}-{value})*({mask})'")
        chain.append("geq=" + ":".join(layers) + f":enable='{active}'")
    elif kind in ("prism", "rgb_glitch"):
        glitch = kind == "rgb_glitch"
        shift = min(150, max(2, round(width*k*(.055 if glitch else .022))))
        gate = f"{active}*lt(mod(n,3),2)" if glitch else active
        if glitch:
            chain.append(f"geq=lum='lum(X+{shift}*sin(13*N+floor(Y/H*16)),Y)':"
                         f"cb='cb(X,Y)':cr='cr(X,Y)':enable='{gate}'")
        chain.append(f"rgbashift=rh={shift}:bh=-{shift}:bv={0 if glitch else shift//2}:enable='{gate}'")
        chain.append("format=yuv420p")
    elif kind in ("dreamy_blur", "cinematic_blur", "motion_blur", "whip_pan"):
        for threshold, radius in ((.06, 5), (.42, 13), (.78, 23)):
            size = max(1, round(radius*k*width/640))
            if kind in ("motion_blur", "whip_pan"):
                blur = f"avgblur=sizeX={min(100, size*2)}:sizeY=2"
            else:
                blur = f"gblur=sigma={size}"
            chain.append(f"{blur}:enable='gt({pulse},{threshold})'")
        if kind == "dreamy_blur":
            chain.append(f"eq=brightness='{.34*k}*{pulse}':saturation=0.85:eval=frame:enable='{active}'")
    return chain


def _beat_pulse_sum_expr(local_beats: List[float], decay: float = 12.0, max_beats: int = 8) -> str:
    """Build a bounded FFmpeg expression summing decaying impulses at local beat timestamps."""
    valid = [round(b, 3) for b in local_beats if b >= 0.0][:max_beats]
    if not valid:
        return "0"
    terms = [f"if(gte(t,{b}),exp(-{decay:.1f}*(t-{b})),0)" for b in valid]
    return f"min(1,{'+'.join(terms)})"


def build_beat_effect_filters(
    effects: List[str],
    local_beats: List[float],
    target_dur: float,
    width: int,
    height: int,
    intensity: float,
    bpm: float = 120.0,
) -> Tuple[List[str], bool]:
    """Return (ffmpeg_filters, has_speed_ramp) for beat-synchronized segment effects."""
    if not effects:
        return [], False

    k = max(0.2, min(1.0, intensity))
    filters: List[str] = []
    has_speed_ramp = "speed_ramp" in effects

    # Ensure at least one beat trigger inside the segment so effects are visibly active
    beats = list(local_beats) if local_beats else [0.05]

    if "bass_zoom" in effects:
        pulse = _beat_pulse_sum_expr(beats, decay=10.0)
        amp = 0.08 + 0.14 * k  # 1.10x to 1.22x punchy bass zoom
        expr = f"1+{amp:.4f}*({pulse})"
        filters.append(
            f"scale=w='trunc({width}*({expr})/2)*2':h='trunc({height}*({expr})/2)*2':eval=frame,"
            f"crop={width}:{height}"
        )

    if "camera_shake" in effects:
        pulse = _beat_pulse_sum_expr(beats, decay=14.0)
        amp_px = max(4, int(round(6 + 14 * k)))
        pad_w = width + amp_px * 2 + 4
        pad_h = height + amp_px * 2 + 4
        pad_w -= pad_w % 2
        pad_h -= pad_h % 2
        filters.append(
            f"scale={pad_w}:{pad_h},"
            f"crop={width}:{height}:"
            f"x='(iw-ow)/2+{amp_px}*sin(t*68)*({pulse})':"
            f"y='(ih-oh)/2+{max(3, amp_px - 2)}*cos(t*55)*({pulse})'"
        )

    # Combine EQ-based effects (beat_flash, rhythmic_pulse) into a single eq filter when possible
    bright_expr_parts: List[str] = []
    contrast_expr_parts: List[str] = []
    sat_expr_parts: List[str] = []

    if "beat_flash" in effects:
        flash_pulse = _beat_pulse_sum_expr(beats, decay=16.0)
        bright_expr_parts.append(f"{0.18 + 0.34 * k:.3f}*({flash_pulse})")

    if "rhythmic_pulse" in effects:
        hz = max(0.5, min(4.0, bpm / 60.0))
        wave = f"pow(0.5+0.5*sin(2*PI*{hz:.3f}*t),3)"
        bright_expr_parts.append(f"{0.04 * k:.3f}*({wave})")
        contrast_expr_parts.append(f"{0.08 + 0.10 * k:.3f}*({wave})")
        sat_expr_parts.append(f"{0.12 + 0.22 * k:.3f}*({wave})")

    if bright_expr_parts or contrast_expr_parts or sat_expr_parts:
        b_expr = "+".join(bright_expr_parts) if bright_expr_parts else "0"
        c_expr = f"1+{'+'.join(contrast_expr_parts)}" if contrast_expr_parts else "1"
        s_expr = f"1+{'+'.join(sat_expr_parts)}" if sat_expr_parts else "1"
        filters.append(f"eq=brightness='{b_expr}':contrast='{c_expr}':saturation='{s_expr}':eval=frame")

    return filters, has_speed_ramp
