"""ImageStudio layout helpers composed from CyUI widgets.

Everything here is specific to this application. CyUI itself (cyui.py, cyui_modules/)
stays untouched: these helpers only combine its cards, property tables, bars and icons
into the page structure used by the studio.
"""
import contextlib
import math

from imgui_bundle import imgui

import cyui
from ui_common import tr

ImVec2 = imgui.ImVec2
FLT_MIN = 1.17549435e-38


def dp(value):
    return cyui.dp(value)


# Segoe MDL2 glyphs used by the studio that CyUI does not name.
EXTRA_GLYPHS = {"folder_open": chr(0xE838)}


def glyph(name):
    """An icon glyph, or an empty string when the icon font is unavailable (Linux)."""
    if not cyui.icons_available():
        return ""
    return EXTRA_GLYPHS.get(name) or getattr(cyui.icon, name)


def with_icon(name, text):
    mark = glyph(name)
    return (mark + "  " + text) if mark else text


# ---- Text ----------------------------------------------------------------------------------


def page_header(title, subtitle=""):
    cyui.heading(tr(title), 1)
    if subtitle:
        with cyui.scoped_color(imgui.Col_.text, cyui.palette().textDim):
            imgui.push_text_wrap_pos(0.0)
            imgui.text_unformatted(tr(subtitle))
            imgui.pop_text_wrap_pos()
    cyui.space(6.0)


def hint(text):
    """Wrapped, faint explanatory text."""
    with cyui.scoped_color(imgui.Col_.text, cyui.palette().textFaint):
        imgui.push_text_wrap_pos(0.0)
        imgui.text_unformatted(text)
        imgui.pop_text_wrap_pos()


def wrapped(text, colour=None):
    with cyui.scoped_color(imgui.Col_.text, colour if colour is not None else cyui.palette().text):
        imgui.push_text_wrap_pos(0.0)
        imgui.text_unformatted(text)
        imgui.pop_text_wrap_pos()


def group_label(text):
    """A small uppercase label above a group of controls."""
    cyui.overline(tr(text).upper(), cyui.palette().textFaint)


# ---- Containers ----------------------------------------------------------------------------


@contextlib.contextmanager
def card(identifier, title="", tone="neutral"):
    """A CyUI card whose title is translated; always closed, whatever happens inside."""
    shown = cyui.begin_card(identifier, tr(title) if title else "", 0.0, tone)
    try:
        yield shown
    finally:
        cyui.end_card()
    cyui.space(8.0)


_label_width = [0.0]


@contextlib.contextmanager
def label_width(width):
    """Sets the label column width (dp) of the forms opened inside; 0 = proportional."""
    previous, _label_width[0] = _label_width[0], width
    try:
        yield
    finally:
        _label_width[0] = previous


@contextlib.contextmanager
def form(identifier, label_width=None):
    """Label / control rows in two aligned columns (CyUI properties)."""
    opened = cyui.begin_properties(identifier, _label_width[0] if label_width is None else label_width)
    try:
        yield opened
    finally:
        if opened:
            cyui.end_properties()


def row(text, help_text=""):
    """Starts a property row: the translated label left, the control fills the right."""
    cyui.property(tr(text), tr(help_text) if help_text else "")


@contextlib.contextmanager
def section(identifier, title, default_open=False, count=None):
    """A collapsible CyUI section. Yields whether it is open."""
    text = tr(title) + (f"  ·  {count}" if count is not None else "")
    opened = cyui.begin_section(text + "###" + identifier, default_open)
    try:
        if opened:
            imgui.indent(dp(2.0))
        yield opened
    finally:
        if opened:
            imgui.unindent(dp(2.0))
            cyui.end_section()


@contextlib.contextmanager
def child(identifier, size=(0.0, 0.0), padding=None, ground=None, border=False, scroll=True):
    flags = imgui.ChildFlags_.always_use_window_padding if padding is not None else 0
    if border:
        flags |= imgui.ChildFlags_.borders
    window_flags = 0 if scroll else (imgui.WindowFlags_.no_scrollbar | imgui.WindowFlags_.no_scroll_with_mouse)
    colours = (imgui.Col_.child_bg, ground) if ground is not None else ()
    variables = (imgui.StyleVar_.window_padding, ImVec2(dp(padding[0]), dp(padding[1]))) if padding is not None else ()
    with cyui.scoped_color(*colours), cyui.scoped_var(*variables):
        imgui.begin_child(identifier, ImVec2(*size), flags, window_flags)
    try:
        yield
    finally:
        imgui.end_child()


@contextlib.contextmanager
def centred_column(identifier, max_width=1080.0):
    """A scrolling page column centred in wide windows."""
    available = imgui.get_content_region_avail().x
    width = min(available, dp(max_width))
    imgui.set_cursor_pos_x(imgui.get_cursor_pos_x() + max(0.0, (available - width) * 0.5))
    with child(identifier, (width, 0.0)):
        yield


def footer_height(lines=1):
    style = imgui.get_style()
    return dp(44.0) * lines + style.item_spacing.y * 2.0 + dp(12.0)


# ---- Fields --------------------------------------------------------------------------------


def choose(identifier, value, values, shown=None):
    """A full-width combo over `values`; `shown` holds their visible (translated) texts."""
    display = list(shown) if shown is not None else [tr(str(item)) for item in values]
    preview = display[values.index(value)] if value in values else str(value)
    with cyui.scoped_id(identifier):
        if imgui.begin_combo("##choice", preview):
            for option, text in zip(values, display):
                selected = value == option
                if imgui.selectable(text, selected)[0]:
                    value = option
                if selected:
                    imgui.set_item_default_focus()
            imgui.end_combo()
    return value


def number(identifier, value, spec):
    """A numeric control bounded by its JSON schema."""
    low, high = spec.get("minimum", -math.inf), spec.get("maximum", math.inf)
    if spec.get("type") == "integer":
        _, value = imgui.input_int("##" + identifier, int(value))
        return int(min(high, max(low, value)))
    value = float(value)
    # Bars suit bounded, coarse values; tiny magnitudes (learning rates) need typed entry.
    if math.isfinite(low) and math.isfinite(high) and high - low <= 30 and low >= -8 and not 0 < low < 0.01:
        fmt = "%.2f" if high - low <= 2 else "%.1f"
        _, value = cyui.slider_bar("##" + identifier, value, low, high, fmt, -FLT_MIN)
        return float(min(high, max(low, round(value, 4))))
    _, value = imgui.input_float("##" + identifier, value, format="%.6g")
    return float(min(high, max(low, value)))


def toggle(identifier, value):
    return cyui.toggle_switch("##" + identifier, bool(value))[1]


def text_input(identifier, value, hint_text="", password=False):
    flags = imgui.InputTextFlags_.password if password else 0
    return imgui.input_text_with_hint("##" + identifier, tr(hint_text) if hint_text else "", str(value), flags)[1]


def path_input(identifier, value, browse, hint_text=""):
    """A path field followed by a browse button; `browse()` returns a path or ''."""
    button = imgui.get_frame_height() + dp(6.0)
    imgui.set_next_item_width(max(dp(60.0), imgui.get_content_region_avail().x - button - imgui.get_style().item_spacing.x))
    value = imgui.input_text_with_hint("##" + identifier, tr(hint_text) if hint_text else "", value)[1]
    imgui.same_line()
    with cyui.scoped_id(identifier):
        if cyui.icon_button(glyph("folder_open") or "...", tr("Browse")):
            value = browse() or value
    return value


def button_row_width(labels):
    style = imgui.get_style()
    return sum(cyui.button_width(text) for text in labels) + style.item_spacing.x * max(0, len(labels) - 1)


def tone_text(tone, text):
    cyui.text_coloured(cyui.tone_colour(tone), text)
