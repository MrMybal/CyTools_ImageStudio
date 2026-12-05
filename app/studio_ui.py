"""Native CyUI workspace; all execution is scheduled by the shared CyTools runtime."""
import copy
import json
import os
from pathlib import Path
import re
import shutil
import sys
from time import monotonic
import uuid
import webbrowser

from imgui_bundle import hello_imgui, imgui

import cyui
import studio_layout as layout
from advanced_ui import Panel
from canvas_ui import ImageCanvas
from cytools_core.transports.http import make_server
from generation_config import recipe, save as save_recipe
from cytools_core import CyToolError
from restoration import resolution
from settings import CATEGORIES, DATA, endpoint, read, save
from studio_runtime import create_runtime
from ui_common import configure_generation, journal, label, preferences, tr

FLT_MIN = layout.FLT_MIN
TERMINAL = {"Failed", "Cancelled", "Completed"}
PROFILE_NAMES = {
    "managed": "ImageStudio installation", "existing": "Installed ComfyUI",
    "local": "Local server", "remote": "Remote server",
}
MODEL_FILES = {"checkpoint": "checkpoints", "diffusion": "diffusion_models",
               "encoder": "text_encoders", "encoder2": "text_encoders", "vae": "vae"}
TASKS = {"txt2img": "Text to image", "img2img": "Image to image", "inpaint": "Inpainting"}
FAMILIES = {"checkpoint": "Checkpoint · SD / SDXL / all-in-one", "flux": "FLUX.1", "flux2": "FLUX.2",
            "qwen": "Qwen Image", "qwen_edit": "Qwen Image Edit", "sd3": "Stable Diffusion 3"}
FIELD_LABELS = {
    "checkpoint": "Checkpoint", "diffusion": "Diffusion model", "encoder": "Text encoder",
    "encoder2": "Second text encoder", "vae": "VAE", "dtype": "Weight precision", "encoder_device": "Encoder device",
    "sampler": "Sampler", "scheduler": "Scheduler", "width": "Width", "height": "Height", "steps": "Steps",
    "batch": "Images", "cfg": "CFG", "guidance": "FLUX guidance", "denoise": "Denoise",
    "inpaint_method": "Inpainting method", "tiled_vae": "Tiled VAE decode", "tile_size": "Tile size",
    "tile_overlap": "Tile overlap", "timeout": "Timeout (seconds)", "seed": "Seed",
    "batch_size": "Batch size", "learning_rate": "Learning rate", "rank": "Rank",
    "grad_accumulation_steps": "Gradient accumulation", "gradient_checkpointing": "Gradient checkpointing",
    "optimizer": "Optimizer", "training_dtype": "Training precision", "offloading": "CPU weight offload",
    "existing_lora": "Continue from LoRA",
    "checkpoint_depth": "Checkpoint depth", "lora_dtype": "LoRA precision", "loss_function": "Loss function",
    "bypass_mode": "Adapter hooks for quantized models", "quantized_backward": "Quantized backward",
    "scale": "Output scale", "sharpen": "Sharpen strength", "resize_method": "Resize method",
    "sharpen_radius": "Sharpen radius", "sharpen_sigma": "Sharpen sigma",
    "engine": "Restoration engine", "overlap": "Tile overlap",
    "memory_percent": "Available memory budget (%)", "precision": "Inference precision",
    "device_output": "Intermediate image memory",
}
HELP = {
    "seed": "-1 draws a random seed; the seed used is returned with the result.",
    "denoise": "How much of the source image is repainted: 0 keeps it, 1 replaces it.",
    "cfg": "How strictly the image follows the prompt.",
    "inpaint_method": "Use conditioning for dedicated inpainting models.",
    "tiled_vae": "Decodes large images in tiles to save VRAM.",
    "dtype": "Lower precision reduces VRAM use for diffusion models.",
    "encoder_device": "Run text encoders on the CPU to free VRAM.",
    "existing_lora": "Continue training an existing adapter instead of starting from zero.",
    "tile_size": "0 adapts the tile to the available memory.",
    "memory_percent": "Share of free accelerator memory the restoration may use.",
}
# (page key = English title, icon, navigation group)
PAGES = (
    ("Studio", "photo", "Create"),
    ("Restoration", "repair", "Create"),
    ("Workflows", "connect", "Create"),
    ("Models", "library", "Resources"),
    ("LoRA training", "presets", "Resources"),
    ("Options", "settings", "System"),
    ("Advanced operations", "code", "System"),
    ("Application log", "document", "System"),
)
OPTION_SECTIONS = (
    ("Connections", "connect"), ("Model folders", "folder_open"), ("Memory", "equalizer"), ("MCP", "link"),
    ("Interface", "colour"), ("Configurations", "save"), ("Installation storage", "cloud"),
    ("Updates", "download"), ("Licenses", "document"),
)
SAVED_SECTIONS = {"Connections", "Model folders", "Memory", "Updates"}
STUDIO_ENGINES = {"generate": "ComfyUI"}
IMAGE_RESULTS = (*STUDIO_ENGINES, "restore_image")
GENERATION_RECIPES = (*IMAGE_RESULTS, "run_workflow", "train_lora")
OPERATION_NAMES = {
    "generate": "Generation", "restore_image": "Restoration", "run_workflow": "Workflow",
    "inspect_workflow": "Workflow inspection", "train_lora": "LoRA training", "inspect_backend": "Model refresh",
    "suggest_models": "Model suggestions", "download_model": "Download", "import_model": "Model installation",
    "install_engine": "ComfyUI installation", "release_memory": "Memory release",
}
# Legacy preference names map onto CyUI themes.
THEME_ALIASES = {"dark": "violet", "light": "light-grey", "classic": "navy"}
UI_ONLY_DEFAULTS = {
    "generate": {"prompt": "", "negative": ""},
    "train_lora": {"dataset": []},
    "run_workflow": {"file": "", "overrides": [], "uploads": []},
    "download_model": {"category": "checkpoints", "filename": "", "url": ""},
    "import_model": {"category": "loras", "filename": "", "file": ""},
}


def theme_key(value):
    return THEME_ALIASES.get(value, value)


def dialog(kind, **kwargs):
    import tkinter as tk
    from tkinter import filedialog
    root = tk.Tk()
    try:
        root.withdraw()
        root.attributes("-topmost", True)
        return getattr(filedialog, kind)(parent=root, **kwargs)
    finally:
        root.destroy()


IMAGE_TYPES = [("Images", "*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff"), ("All files", "*.*")]


def update_theme():
    values = preferences.values
    cyui.apply(theme_key(values["theme"]), values.get("density", "comfortable"))
    imgui.get_style().font_scale_main = values["font_scale"]
    cyui.set_locale(values["language"])
    # Disabled actions must read as unavailable on every theme.
    imgui.get_style().disabled_alpha = 0.38


def tooltip_disabled(text):
    if text and imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
        imgui.set_tooltip(text)


class Studio:
    def __init__(self, runtime, actor, session):
        self.runtime, self.actor, self.session = runtime, actor, session
        self.config = read()
        self.saved_config = copy.deepcopy(self.config)
        self.schemas = {op["id"]: op["inputSchema"] for op in runtime.descriptor["operations"]}
        self.forms = {op: self.defaults(op) for op, schema in self.schemas.items() if "properties" in schema}
        self.profile = self.config["profile"]
        self.generation_engine = "generate"
        self.operation = self.generation_engine
        self.page = "Studio"
        self.active = None
        self.result_job = None
        self.results = []
        self.result_index = -1
        self.inventory = {}
        self.inspection = {}
        self.source, self.preview = ImageCanvas(), ImageCanvas()
        self.canvas_output = False
        self._error = ""
        self._message = ""
        self.http = None
        self.frames = 0
        self.last_poll = 0.0
        self.root_draft = ""
        self.root_type = "library"
        self.advanced = Panel(runtime, actor)
        self.library = json.loads(Path(__file__).with_name("model_catalog.json").read_text(encoding="utf-8"))
        self.catalog_choice = -1
        self.suggestions = []
        self.current_theme = None
        self.hf_token = ""
        self.server_token = {"local": "", "remote": ""}
        self.options_section = OPTION_SECTIONS[0][0]
        self.model_filter = ""
        self.input_filter = ""
        self.configuration_name = "configuration"
        self.configuration_path = ""
        self.licenses = None
        self.dependencies = None

    # ---- State --------------------------------------------------------------------------

    @property
    def error(self):
        return self._error

    @error.setter
    def error(self, value):
        value = str(value or "")
        if value and value != self._error:
            cyui.notify(value, "error", 8.0)
            journal.write(value, "WARNING")
        self._error = value

    @property
    def message(self):
        return self._message

    @message.setter
    def message(self, value):
        value = str(value or "")
        if value:
            cyui.notify(value, "success", 4.0)
        self._message = value

    def defaults(self, operation):
        properties = self.schemas[operation].get("properties", {})
        values = {key: copy.deepcopy(spec["default"]) for key, spec in properties.items() if "default" in spec}
        for key, value in UI_ONLY_DEFAULTS.get(operation, {}).items():
            values.setdefault(key, copy.deepcopy(value))
        return values

    def capture(self):
        return {"operationId": self.operation, "parameters": self.payload(self.operation)}

    def restore(self, value):
        operation = value["operationId"]
        if operation not in GENERATION_RECIPES:
            self.advanced.restore(value)
            self.page = "Advanced operations"
            return
        self.operation = operation
        self.forms[operation] = self.defaults(operation)
        self.forms[operation].update(value["parameters"])
        if value["parameters"].get("profile"):
            self.profile = value["parameters"]["profile"]
        if operation in STUDIO_ENGINES:
            self.generation_engine = operation
        self.page = ({"run_workflow": "Workflows", "train_lora": "LoRA training", "restore_image": "Restoration"}
                     .get(operation, "Studio"))
        if operation in ("generate", "restore_image"):
            file = value["parameters"].get("image")
            if file:
                self.source.load(file)
                if operation == "generate" and value["parameters"].get("mask"):
                    self.source.load_mask(value["parameters"]["mask"])
                self.canvas_output = False
            else:
                self.source.reset()

    def payload(self, operation):
        data = copy.deepcopy(self.forms[operation])
        if "profile" in self.schemas[operation].get("properties", {}):
            data["profile"] = self.profile
        if operation == "generate":
            if self.source.path:
                data["image"] = str(self.source.path)
            if data["mode"] == "inpaint":
                data["mask"] = self.source.save_mask() or data.get("mask", "")
        if operation == "restore_image" and self.source.path:
            data["image"] = str(self.source.path)
        if operation == "run_workflow" and data.get("graph"):
            data.pop("file", None)
        return {key: value for key, value in data.items() if value != "" or key in ("prompt", "negative")}

    def submit(self, operation, data=None):
        if self.active:
            return
        try:
            params = self.payload(operation) if data is None else data
            job = self.runtime.submit(self.actor, self.session, operation, params)
            self.active = job
            self.last_poll = 0
            self.error = ""
            self._message = ""
            if preferences.values["autosave_generation"] and operation in GENERATION_RECIPES:
                item = recipe(self.runtime.descriptor, operation, params, job_id=job["jobId"])
                save_recipe(DATA / "configurations/autosave" / (job["jobId"] + ".json"), item)
        except Exception as exc:
            self.error = str(exc)

    def poll(self):
        if not self.active or monotonic() - self.last_poll < 0.15:
            return
        self.last_poll = monotonic()
        try:
            self.active = self.runtime.get_job(self.actor, self.active["jobId"])
        except Exception as exc:
            self.active = None
            self.error = str(exc)
            return
        if self.active["state"] not in TERMINAL:
            return
        job, self.active = self.active, None
        operation = job["operationId"]
        if job["state"] != "Completed":
            if job["state"] == "Cancelled":
                cyui.notify(tr("Cancelled"), "warning", 4.0)
            else:
                self.error = (job.get("error") or {}).get("message", job["state"])
            return
        result = job["outputs"]
        if operation == "inspect_backend":
            profile = (job.get("parameters") or {}).get("profile", self.profile)
            self.inventory[profile] = result
            self.message = tr("Model list refreshed")
        elif operation == "suggest_models":
            self.suggestions = result["candidates"]
            if not self.suggestions:
                cyui.notify(tr("No matching model recipe on this server."), "warning", 5.0)
            else:
                self.message = tr("Suggested recipes") + f" · {len(self.suggestions)}"
        elif operation == "inspect_workflow":
            self.inspection = result
            self.message = tr("Workflow inspected")
        elif operation in GENERATION_RECIPES:
            self.message = tr(OPERATION_NAMES[operation]) + " · " + tr("Completed")
            self.result_job = job
            self.results = result["assets"]
            self.result_index = next((index for index, asset in enumerate(self.results) if asset["mimeType"].startswith("image/")), -1)
            if self.result_index >= 0:
                try:
                    self.show_result(self.result_index)
                except (OSError, ValueError) as error:
                    self.canvas_output = False
                    self.error = str(error)
                if operation in IMAGE_RESULTS:
                    self.page = "Restoration" if operation == "restore_image" else "Studio"
        elif operation in ("import_model", "download_model"):
            self.message = tr("Model installed") + " · " + Path(result["file"]).name
            self.inventory.pop(self.profile, None)
        else:
            self.message = tr(OPERATION_NAMES.get(operation, operation)) + " · " + tr("Completed")

    def show_result(self, index):
        self.result_index = index
        self.preview.load(self.results[index]["file"])
        self.canvas_output = True

    def options(self, category):
        return [entry["name"] for entry in self.inventory.get(self.profile, {}).get("models", {}).get(category, [])]

    def busy(self, *operations):
        return bool(self.active) and (not operations or self.active["operationId"] in operations)

    # ---- Fields -------------------------------------------------------------------------

    def named(self, identifier, current, category, hint="Exact file name"):
        options = self.options(category)
        if not options:
            return layout.text_input(identifier, current, hint)
        return layout.choose(identifier, current, ["", *options], [tr("Select a file"), *options])

    def field(self, op, name, title=None):
        """A property row for one schema field."""
        spec = self.schemas[op]["properties"][name]
        layout.row(title or FIELD_LABELS.get(name, name), HELP.get(name, ""))
        form = self.forms[op]
        value = form.get(name, spec.get("default", ""))
        if name in ("sampler", "scheduler"):
            entries = self.inventory.get(self.profile, {}).get(name + "s", [])
            if entries:
                form[name] = layout.choose(name, value, entries, entries)
                return
        if "enum" in spec:
            form[name] = layout.choose(name, value, spec["enum"])
        elif spec["type"] in ("integer", "number"):
            form[name] = layout.number(name, value, spec)
        elif spec["type"] == "boolean":
            form[name] = layout.toggle(name, value)
        else:
            form[name] = layout.text_input(name, value)

    def models_form(self, form, identifier):
        with layout.form("##models-" + identifier) as opened:
            if not opened:
                return
            layout.row("Model family")
            previous = form["family"]
            form["family"] = layout.choose("family", previous, list(FAMILIES), [tr(value) for value in FAMILIES.values()])
            if form["family"] != previous and form is self.forms["generate"]:
                if form["family"] in ("qwen", "qwen_edit", "flux", "flux2"):
                    form["cfg"] = 1.0 if form["family"] in ("flux", "flux2") else 2.5
                if form["family"] == "qwen_edit":
                    form["mode"] = "img2img"
            fields = ("checkpoint",) if form["family"] == "checkpoint" else ("diffusion", "encoder", "vae")
            if form["family"] == "flux":
                fields += ("encoder2",)
            for field in fields:
                layout.row(FIELD_LABELS[field])
                form[field] = self.named(field, form.get(field, ""), MODEL_FILES[field])

    def missing_models(self, form):
        fields = ("checkpoint",) if form["family"] == "checkpoint" else ("diffusion", "encoder", "vae")
        if form["family"] == "flux":
            fields += ("encoder2",)
        return [FIELD_LABELS[field] for field in fields if not str(form.get(field, "")).strip()]

    def run_button(self, operation, text, action, reason="", width=-FLT_MIN):
        """The main action of a page; it becomes a progress bar while its job runs."""
        height = layout.dp(38.0)
        if self.busy(operation):
            progress = self.active.get("progress") or {}
            percent = progress.get("percent")
            step = tr(progress.get("currentStep") or self.active["state"])
            overlay = f"{step} · {percent:.0f}%" if percent is not None else step
            cancel = cyui.button_width(tr("Cancel")) + layout.dp(16.0)
            room = imgui.get_content_region_avail().x if width < 0 else width
            width = max(layout.dp(60.0), room - cancel - imgui.get_style().item_spacing.x)
            cyui.progress_bar(percent / 100 if percent is not None else -1.0, (width, height), overlay)
            imgui.same_line()
            if cyui.danger_button(label("Cancel"), (cancel, height)):
                self.runtime.cancel(self.actor, self.active["jobId"])
            return
        blocked = reason or (tr("Another job is running.") if self.active else "")
        with cyui.scoped_disabled(bool(blocked)):
            if cyui.primary_button(text + "###run-" + operation, (width, height)):
                action()
        tooltip_disabled(blocked)

    # ---- Frame chrome -------------------------------------------------------------------

    def top_bar(self):
        p = cyui.palette()
        if cyui.begin_top_bar("##studio-top", layout.dp(50.0)):
            size = imgui.get_frame_height()
            origin = imgui.get_cursor_screen_pos()
            draw = imgui.get_window_draw_list()
            corner = imgui.ImVec2(origin.x + size, origin.y + size)
            draw.add_rect_filled(origin, corner, p.accent, layout.dp(6.0))
            cyui.centred_text(draw, origin, corner, p.accentText, layout.glyph("photo") or "IS")
            imgui.dummy(imgui.ImVec2(size, size))
            imgui.same_line(0.0, layout.dp(10.0))
            imgui.align_text_to_frame_padding()
            with cyui.scoped_font(cyui.bold_font(), 1.08):
                imgui.text_unformatted("ImageStudio")
            imgui.same_line(0.0, layout.dp(6.0))
            imgui.align_text_to_frame_padding()
            cyui.text_faint("CyTools")
            imgui.same_line(0.0, layout.dp(28.0))
            imgui.align_text_to_frame_padding()
            cyui.text_dim(tr("Backend"))
            imgui.same_line()
            imgui.set_next_item_width(layout.dp(220.0))
            old = self.profile
            self.profile = layout.choose("backend", old, list(PROFILE_NAMES), [tr(value) for value in PROFILE_NAMES.values()])
            if old != self.profile:
                self.suggestions.clear()
            imgui.same_line()
            with cyui.scoped_disabled(bool(self.active)):
                if cyui.icon_text_button(layout.glyph("refresh"), label("Refresh models"), "outline"):
                    self.submit("inspect_backend")
            data = self.inventory.get(self.profile, {})
            if self.busy("inspect_backend"):
                tone, status = "warning", tr("Connecting…")
            elif data:
                tone, status = "success", tr("Connected")
            else:
                tone, status = "neutral", tr("Not inspected")
            details = status
            if data.get("devices"):
                device = data["devices"][0]
                ram = data.get("system", {}).get("ram_free", 0) / 1024**3
                usage = f"{ram:.1f} GiB RAM"
                if device.get("type") != "cpu":
                    usage = f"{device.get('vram_free', 0) / 1024**3:.1f} GiB VRAM  ·  {usage}"
                details = f"{device.get('name', 'ComfyUI')}  ·  {usage}"
            width = imgui.calc_text_size(details).x + layout.dp(22.0)
            imgui.same_line()
            cyui.align_right(width)
            imgui.set_cursor_pos_y(imgui.get_cursor_pos_y() + imgui.get_style().frame_padding.y)
            cyui.status_dot(p.textFaint if tone == "neutral" else cyui.tone_colour(tone), status)
            imgui.same_line(0.0, layout.dp(4.0))
            cyui.text_dim(details)
        cyui.end_top_bar()

    def sidebar(self):
        if cyui.begin_sidebar("##studio-nav", 208.0):
            group = None
            for key, icon, section in PAGES:
                if section != group:
                    if group is not None:
                        cyui.space(4.0)
                    cyui.sidebar_group(tr(section).upper())
                    group = section
                badge = ""
                if key == "LoRA training" and self.forms["train_lora"]["dataset"]:
                    badge = str(len(self.forms["train_lora"]["dataset"]))
                elif key == "Models" and self.inventory.get(self.profile):
                    badge = str(sum(len(v) for v in self.inventory[self.profile].get("models", {}).values()))
                if cyui.sidebar_item(layout.glyph(icon), tr(key) + "##nav-" + key, self.page == key, badge):
                    self.page = key
            line = imgui.get_text_line_height_with_spacing()
            bottom = imgui.get_window_height() - imgui.get_style().window_padding.y - line * 2.2
            if imgui.get_cursor_pos_y() < bottom:
                imgui.set_cursor_pos_y(bottom)
            cyui.divider(4.0)
            colour = cyui.palette().success if self.http else cyui.palette().textFaint
            cyui.status_dot(colour, self.http.mcp_url if self.http else "")
            imgui.same_line(0.0, layout.dp(4.0))
            cyui.text_faint(tr("MCP active") if self.http else tr("MCP off"))
            if imgui.is_item_clicked():
                self.page, self.options_section = "Options", "MCP"
        cyui.end_sidebar()

    def status_bar(self):
        if cyui.begin_status_bar("##studio-status"):
            if self.active:
                progress = self.active.get("progress") or {}
                percent = progress.get("percent")
                step = tr(progress.get("currentStep") or self.active["state"])
                text = tr(OPERATION_NAMES.get(self.active["operationId"], self.active["operationId"])) + " · " + step
                if percent is not None:
                    text += f" · {percent:.0f}%"
                cyui.status_text("info", text)
            elif self.error:
                first = self.error.splitlines()[0] if self.error else ""
                cyui.status_text("error", first[:180] + ("…" if len(first) > 180 else ""))
                if imgui.is_item_hovered():
                    imgui.set_tooltip(self.error + "\n\n" + tr("Click to dismiss"))
                if imgui.is_item_clicked():
                    self._error = ""
            else:
                cyui.status_text("neutral", tr("Ready"))
            right = tr(PROFILE_NAMES[self.profile])
            if self.result_job:
                right = tr("Last job") + " " + self.result_job["jobId"][:8] + "   ·   " + right
            with cyui.scoped_font(None, 0.86):
                width = imgui.calc_text_size(right).x
            imgui.same_line()
            cyui.align_right(width + layout.dp(4.0))
            cyui.status_text("neutral", right)
        cyui.end_status_bar()

    def workspace(self):
        viewport = imgui.get_main_viewport()
        imgui.set_next_window_pos(viewport.work_pos)
        imgui.set_next_window_size(viewport.work_size)
        flags = (imgui.WindowFlags_.no_decoration | imgui.WindowFlags_.no_move | imgui.WindowFlags_.no_saved_settings
                 | imgui.WindowFlags_.no_bring_to_front_on_focus | imgui.WindowFlags_.no_scroll_with_mouse)
        if hasattr(imgui.WindowFlags_, "no_docking"):
            flags |= imgui.WindowFlags_.no_docking
        with cyui.scoped_var(imgui.StyleVar_.window_padding, imgui.ImVec2(layout.dp(18.0), layout.dp(14.0)),
                             imgui.StyleVar_.window_rounding, 0.0, imgui.StyleVar_.window_border_size, 0.0):
            imgui.begin("##studio-workspace", None, flags)
        try:
            pages = {
                "Studio": self.generation, "Restoration": self.restoration, "Workflows": self.workflows,
                "Models": self.model_library, "LoRA training": self.training, "Options": self.preferences_panel,
                "Advanced operations": self.advanced_page, "Application log": self.log_page,
            }
            pages.get(self.page, self.generation)()
        except Exception as error:  # keep the window usable; the message reaches the status bar
            self.error = str(error) or type(error).__name__
        finally:
            imgui.end()

    # ---- Canvas pages -------------------------------------------------------------------

    def canvas_workspace(self, inspector, footer, *, allow_mask=True):
        avail = imgui.get_content_region_avail()
        spacing = layout.dp(14.0)
        panel = min(max(layout.dp(370.0), avail.x * 0.31), layout.dp(480.0))
        panel = min(panel, max(layout.dp(290.0), avail.x - layout.dp(280.0)))
        with layout.child("##canvas-column", (max(layout.dp(200.0), avail.x - panel - spacing), 0.0), scroll=False):
            self.canvas_panel(allow_mask=allow_mask)
        imgui.same_line(0.0, spacing)
        with layout.child("##inspector", (0.0, 0.0), scroll=False):
            footer_height = layout.dp(38.0) + imgui.get_text_line_height_with_spacing() + layout.dp(26.0)
            with layout.child("##inspector-scroll", (0.0, -footer_height), padding=(0.0, 0.0)), layout.label_width(134.0):
                inspector()
            cyui.divider(5.0)
            footer()

    def canvas_panel(self, *, allow_mask=True):
        source = self.source
        mode = self.forms["generate"]["mode"]
        pictures = [index for index, asset in enumerate(self.results) if asset["mimeType"].startswith("image/")]
        viewing = self.canvas_output and self.result_index >= 0
        paint = allow_mask and not self.canvas_output and mode == "inpaint" and source.path is not None
        if cyui.begin_toolbar("##canvas-tools"):
            if cyui.icon_text_button(layout.glyph("open_file"), label("Open image"), "ghost"):
                path = dialog("askopenfilename", filetypes=IMAGE_TYPES)
                if path:
                    source.load(path)
                    self.forms["generate"].pop("mask", None)
                    self.canvas_output = False
            imgui.same_line()
            if cyui.icon_button(layout.glyph("full_screen") or "[ ]", tr("Fit view")):
                (self.preview if self.canvas_output else source).fit = True
            if pictures:
                cyui.toolbar_separator()
                changed, view = cyui.segmented("##canvas-view", [tr("Source"), tr("Result")], 1 if self.canvas_output else 0)
                if changed:
                    if view:
                        self.show_result(self.result_index if self.result_index in pictures else pictures[0])
                    else:
                        self.canvas_output = False
                if viewing and len(pictures) > 1:
                    position = pictures.index(self.result_index) if self.result_index in pictures else 0
                    imgui.same_line()
                    if cyui.icon_button(layout.glyph("chevron_left") or "<", tr("Previous image")):
                        self.show_result(pictures[(position - 1) % len(pictures)])
                    imgui.same_line()
                    imgui.align_text_to_frame_padding()
                    cyui.text_dim(f"{position + 1} / {len(pictures)}")
                    imgui.same_line()
                    if cyui.icon_button(layout.glyph("chevron_right") or ">", tr("Next image")):
                        self.show_result(pictures[(position + 1) % len(pictures)])
            if viewing:
                asset = self.results[self.result_index]
                cyui.toolbar_separator()
                if allow_mask and cyui.icon_text_button(layout.glyph("back"), label("Use as source"), "ghost"):
                    source.load(asset["file"])
                    self.forms["generate"].pop("mask", None)
                    self.canvas_output = False
                    if self.forms["generate"]["mode"] == "txt2img":
                        self.forms["generate"]["mode"] = "img2img"
                    imgui.same_line()
                imgui.same_line()
                if cyui.icon_button(layout.glyph("save") or "S", tr("Save image")):
                    filename = dialog("asksaveasfilename", initialfile=asset["name"],
                                      defaultextension=Path(asset["name"]).suffix)
                    if filename:
                        shutil.copyfile(asset["file"], filename)
                        self.message = tr("Image saved")
                imgui.same_line()
                if cyui.icon_button(layout.glyph("export_file") or "E", tr("Export job files")):
                    self.export()
            if paint:
                cyui.toolbar_separator()
                changed, erase = cyui.segmented("##brush-mode", [tr("Paint"), tr("Erase")], 1 if source.erase else 0)
                source.erase = bool(erase)
                imgui.same_line()
                imgui.align_text_to_frame_padding()
                cyui.text_dim(tr("Brush"))
                imgui.same_line()
                _, brush = cyui.slider_bar("##brush", float(source.brush), 3.0, 250.0, "%.0f px", layout.dp(120.0))
                source.brush = int(round(brush))
                imgui.same_line()
                if cyui.icon_button(layout.glyph("undo") or "U", tr("Undo mask")):
                    source.undo_mask()
                    self.forms["generate"].pop("mask", None)
                imgui.same_line()
                if cyui.icon_button(layout.glyph("trash") or "X", tr("Clear mask")):
                    source.clear()
                    self.forms["generate"].pop("mask", None)
                imgui.same_line()
                if cyui.icon_button(layout.glyph("import_file") or "M", tr("Load mask")):
                    mask = dialog("askopenfilename", filetypes=IMAGE_TYPES)
                    if mask:
                        source.load_mask(mask)
        cyui.end_toolbar()
        info = imgui.get_text_line_height_with_spacing() + layout.dp(6.0)
        view = self.preview if self.canvas_output else source
        with layout.child("##canvas-area", (0.0, -info), padding=(0.0, 0.0), scroll=False):
            view.draw(paint=paint, empty=(tr("No image yet"), tr("Open an image or generate one to begin"),
                                          layout.glyph("photo")))
        cyui.space(2.0)
        if viewing:
            asset = self.results[self.result_index]
            cyui.text_faint(f"{asset['name']}  ·  {asset['width']} × {asset['height']}")
        elif source.path:
            width, height = source.original_size
            cyui.text_faint(f"{source.path.name}  ·  {width} × {height}")
        else:
            cyui.text_faint(tr("No source image"))
        hint = tr("Wheel to zoom · Middle drag or Space + drag to pan")
        if paint:
            hint = tr("Paint the area to regenerate") + "  ·  " + hint
        imgui.same_line()
        cyui.align_right(imgui.calc_text_size(hint).x)
        cyui.text_faint(hint)

    def generation(self):
        self.operation = self.generation_engine
        self.canvas_workspace(self.generation_inspector, self.generation_footer, allow_mask=self.operation == "generate")

    def generation_inspector(self):
        self.operation = self.generation_engine

        p = self.forms["generate"]
        layout.group_label("Task")
        modes = list(TASKS)
        changed, index = cyui.segmented("##task", [tr(TASKS[mode]) for mode in modes], modes.index(p["mode"]), -1.0)
        p["mode"] = modes[index]
        cyui.space(6.0)
        if p["mode"] != "txt2img" and not self.source.path:
            cyui.callout("warning", tr("Open a source image on the canvas."))
            cyui.space(6.0)
        elif p["mode"] == "inpaint" and self.source.path and (self.source.mask is None or self.source.mask.getbbox() is None):
            cyui.callout("info", tr("Paint the area to regenerate on the canvas, or load a mask."))
            cyui.space(6.0)
        with layout.card("##model-card", "Model"):
            if not self.inventory.get(self.profile):
                layout.hint(tr("Refresh the selected server to choose models from a list."))
                cyui.space(4.0)
            self.models_form(p, "generate")
            cyui.space(4.0)
            with cyui.scoped_disabled(bool(self.active)):
                if cyui.icon_text_button(layout.glyph("lightbulb"), label("Suggest installed models"), "outline"):
                    self.submit("suggest_models", {"profile": self.profile, "mode": p["mode"]})
            candidates = [item for item in self.suggestions if item["parameters"]["mode"] == p["mode"]]
            if candidates:
                imgui.same_line()
                imgui.set_next_item_width(-FLT_MIN)
                selected = layout.choose("suggestion", -1, [-1, *range(len(candidates))],
                                         [tr("Select a recipe"), *(item["name"] for item in candidates)])
                if selected >= 0:
                    p.update(candidates[selected]["parameters"])
        with layout.card("##prompt-card", "Prompt"):
            _, p["prompt"] = imgui.input_text_multiline("##prompt", p["prompt"], imgui.ImVec2(-FLT_MIN, layout.dp(112.0)))
            cyui.space(2.0)
            cyui.text_dim(tr("Negative prompt"))
            _, p["negative"] = imgui.input_text_multiline("##negative", p["negative"], imgui.ImVec2(-FLT_MIN, layout.dp(58.0)))
        with layout.section("sampling", "Image and sampling", default_open=True) as opened:
            if opened:
                with layout.form("##sampling") as table:
                    if table:
                        self.size_row(p)
                        self.field("generate", "batch")
                        self.field("generate", "steps")
                        self.field("generate", "cfg")
                        if p["family"] == "flux":
                            self.field("generate", "guidance")
                        self.seed_row("generate")
                        self.field("generate", "sampler")
                        self.field("generate", "scheduler")
                        if p["mode"] != "txt2img":
                            self.field("generate", "denoise")
                        if p["mode"] == "inpaint":
                            self.field("generate", "inpaint_method")
        with layout.section("performance", "Memory and precision") as opened:
            if opened:
                with layout.form("##performance") as table:
                    if table:
                        if p["family"] != "checkpoint":
                            self.field("generate", "dtype")
                            self.field("generate", "encoder_device")
                        self.field("generate", "tiled_vae")
                        if p["tiled_vae"]:
                            self.field("generate", "tile_size")
                            self.field("generate", "tile_overlap")
                        self.field("generate", "timeout")
        self.list_section("loras", "LoRA", 12, lambda: {"name": "", "model_strength": 1., "clip_strength": 1.},
                          self.lora_row)
        self.list_section("controls", "ControlNet", 8, lambda: {"model": "", "image": "", "preprocess": "none",
                          "strength": 1., "start": 0., "end": 1., "low": 0.4, "high": 0.8}, self.control_row)





    def size_row(self, p):
        layout.row("Size")
        style = imgui.get_style()
        button = imgui.get_frame_height() + layout.dp(2.0)
        buttons = 2 if self.source.path else 1
        width = (imgui.get_content_region_avail().x - button * buttons - style.item_spacing.x * (buttons + 1)
                 - imgui.calc_text_size("×").x - style.item_spacing.x) / 2
        spec = self.schemas["generate"]["properties"]
        imgui.set_next_item_width(max(layout.dp(48.0), width))
        _, value = imgui.input_int("##width", p["width"], 0)
        p["width"] = min(spec["width"]["maximum"], max(spec["width"]["minimum"], value))
        imgui.same_line()
        cyui.text_faint("×")
        imgui.same_line()
        imgui.set_next_item_width(max(layout.dp(48.0), width))
        _, value = imgui.input_int("##height", p["height"], 0)
        p["height"] = min(spec["height"]["maximum"], max(spec["height"]["minimum"], value))
        imgui.same_line()
        if cyui.icon_button(layout.glyph("sync") or "<>", tr("Swap width and height")):
            p["width"], p["height"] = p["height"], p["width"]
        if self.source.path:
            imgui.same_line()
            if cyui.icon_button(layout.glyph("crop") or "#", tr("Use source dimensions")):
                stride = 16 if p["family"] == "flux2" else 8
                p["width"], p["height"] = [min(4096, max(64, round(side / stride) * stride)) for side in self.source.original_size]

    def seed_row(self, operation):
        p = self.forms[operation]
        spec = self.schemas[operation]["properties"]["seed"]
        layout.row("Seed", HELP["seed"] if spec.get("minimum", 0) < 0 else "")
        button = imgui.get_frame_height() + layout.dp(2.0)
        imgui.set_next_item_width(imgui.get_content_region_avail().x - button - imgui.get_style().item_spacing.x)
        _, value = imgui.input_int("##seed", int(p["seed"]), 0)
        p["seed"] = int(min(spec["maximum"], max(spec["minimum"], value)))
        imgui.same_line()
        random = spec.get("minimum", 0) < 0
        if cyui.icon_button(layout.glyph("shuffle") or "?", tr("Random seed") if random else tr("New seed")):
            p["seed"] = -1 if random else int.from_bytes(os.urandom(4), "little")

    def list_section(self, key, title, limit, add, draw):
        items = self.forms["generate"][key]
        with layout.section(key, title, count=len(items)) as opened:
            if not opened:
                return
            removed = None
            for index, item in enumerate(items):
                with cyui.scoped_id(index), layout.card("##item"):
                    cyui.heading(f"{title} {index + 1}", 3)
                    imgui.same_line()
                    cyui.align_right(imgui.get_frame_height())
                    if cyui.icon_button(layout.glyph("trash") or "x", tr("Remove")):
                        removed = index
                    with layout.form("##fields") as table:
                        if table:
                            draw(item)
            if removed is not None:
                items.pop(removed)
            with cyui.scoped_disabled(len(items) >= limit):
                if cyui.button(layout.with_icon("add", tr("Add") + " " + title) + "###add-" + key, "outline", (-FLT_MIN, 0.0)):
                    items.append(add())

    def lora_row(self, item):
        layout.row("LoRA file")
        item["name"] = self.named("lora", item["name"], "loras")
        layout.row("Model strength")
        _, value = cyui.slider_bar("##model-strength", float(item["model_strength"]), -2.0, 2.0, "%.2f", -FLT_MIN)
        item["model_strength"] = round(value, 2)
        layout.row("Encoder strength")
        _, value = cyui.slider_bar("##clip-strength", float(item["clip_strength"]), -2.0, 2.0, "%.2f", -FLT_MIN)
        item["clip_strength"] = round(value, 2)

    def control_row(self, item):
        layout.row("ControlNet model")
        item["model"] = self.named("controlnet", item["model"], "controlnet")
        layout.row("Control image")
        item["image"] = layout.path_input("control-image", item["image"],
                                          lambda: dialog("askopenfilename", filetypes=IMAGE_TYPES), "Image file")
        if self.source.path:
            layout.row("")
            if cyui.button(label("Use canvas source"), "ghost", small=True):
                item["image"] = str(self.source.path)
        layout.row("Preprocessor")
        item["preprocess"] = layout.choose("preprocess", item["preprocess"], ["none", "canny"], [tr("Prepared map"), "Canny"])
        for key, title, bound in (("strength", "Strength", 2.0), ("start", "Start", 1.0), ("end", "End", 1.0)):
            layout.row(title)
            _, value = cyui.slider_bar("##" + key, float(item[key]), 0.0, bound, "%.2f", -FLT_MIN)
            item[key] = round(value, 3)
        if item["preprocess"] == "canny":
            for key, title in (("low", "Canny low"), ("high", "Canny high")):
                layout.row(title)
                _, value = cyui.slider_bar("##" + key, float(item[key]), 0.0, 1.0, "%.2f", -FLT_MIN)
                item[key] = round(value, 3)

    def generation_footer(self):
        p = self.forms["generate"]
        seed = tr("Random seed") if p["seed"] < 0 else f"{tr('Seed')} {p['seed']}"
        count = f"{p['batch']} × " if p["batch"] > 1 else ""
        cyui.text_faint(f"{count}{p['width']} × {p['height']}  ·  {p['steps']} {tr('Steps').lower()}  ·  {seed}")
        reason = ""
        missing = self.missing_models(p)
        if missing:
            reason = tr("Select a model:") + " " + ", ".join(tr(name) for name in missing)
        elif p["mode"] != "txt2img" and not self.source.path:
            reason = tr("Open a source image on the canvas.")
        self.run_button("generate", layout.with_icon("play", tr("Generate")), lambda: self.submit("generate"), reason)

    def restoration(self):
        self.operation = "restore_image"
        self.canvas_workspace(self.restoration_inspector, self.restoration_footer, allow_mask=False)

    def restoration_inspector(self):
        operation = "restore_image"
        p = self.forms[operation]
        if not self.source.path:
            cyui.callout("info", tr("Open the photo to restore on the canvas."))
            cyui.space(6.0)
        available = self.options("upscale_models")
        recommended = {}
        for model in self.library:
            field = model.get("restorationRole")
            if field:
                name = next((name for name in available if Path(name).name == model["download"]["filename"]), "")
                if name:
                    recommended[field] = name
        with layout.card("##pipeline", "Restoration pipeline"):
            layout.hint(tr("Each stage is optional. Artifact removal and enhancement use 1× models."))
            cyui.space(4.0)
            with layout.form("##stages") as table:
                if table:
                    for number, (field, title, help_text) in enumerate((
                            ("deblock_model", "Deblocking", "Compression artifact model"),
                            ("upscale_model", "Upscaling", "Super-resolution model"),
                            ("enhance_model", "Enhancement", "Detail enhancement model")), 1):
                        layout.row(f"{number} · {tr(title)}", help_text)
                        p[field] = self.named(field, p.get(field, ""), "upscale_models", "None")
            if recommended:
                cyui.space(4.0)
                if cyui.icon_text_button(layout.glyph("lightbulb"), label("Use recommended installed models"), "outline"):
                    p.update(recommended)
                    if "upscale_model" in recommended and p["scale"] == 1 and not p["width"] and not p["height"]:
                        p["scale"] = 2.0
        with layout.card("##output", "Output"):
            with layout.form("##output-form") as table:
                if table:
                    layout.row("Output scale", "Ignored when both output dimensions are set.")
                    _, value = cyui.slider_bar("##scale", float(p["scale"]), 0.25, 8.0, "%.2f×", -FLT_MIN)
                    p["scale"] = round(value * 4) / 4
                    if self.source.path:
                        layout.row("Result size")
                        try:
                            width, height = resolution(p, self.source.original_size)
                            sw, sh = self.source.original_size
                            imgui.align_text_to_frame_padding()
                            imgui.text(f"{sw} × {sh}  →  {width} × {height}")
                        except CyToolError:
                            imgui.align_text_to_frame_padding()
                            layout.tone_text("warning", tr("Check the output dimensions."))
                    self.field(operation, "sharpen")
        with layout.section("size", "Exact size and sharpening") as opened:
            if opened:
                layout.hint(tr("Set both dimensions to zero for proportional scale."))
                with layout.form("##size-form") as table:
                    if table:
                        for field in ("width", "height", "resize_method", "sharpen_radius", "sharpen_sigma"):
                            self.field(operation, field)
        with layout.section("accelerator", "Accelerator and memory") as opened:
            if opened:
                info = self.inventory.get(self.profile)
                if info and not info.get("adaptiveRestoration"):
                    cyui.callout("warning", tr("This server exposes standard restoration. Adaptive controls require the ImageStudio node."))
                    cyui.space(4.0)
                with layout.form("##accelerator-form") as table:
                    if table:
                        self.field(operation, "engine")
                        if p["engine"] != "standard":
                            layout.row("Restoration tile size", HELP["tile_size"])
                            _, value = imgui.input_int("##restore-tile", p["tile_size"], 64, 512)
                            spec = self.schemas[operation]["properties"]["tile_size"]
                            p["tile_size"] = min(spec["maximum"], max(spec["minimum"], value))
                            for field in ("overlap", "memory_percent", "precision", "device_output"):
                                self.field(operation, field)
                        self.field(operation, "timeout")

    def restoration_footer(self):
        p = self.forms["restore_image"]
        stages = sum(bool(p.get(field)) for field in ("deblock_model", "upscale_model", "enhance_model"))
        cyui.text_faint(f"{stages} / 3 {tr('Stages').lower()}  ·  {tr('Output scale')} {p['scale']:g}×")
        reason = "" if self.source.path else tr("Open the photo to restore on the canvas.")
        self.run_button("restore_image", layout.with_icon("play", tr("Run restoration")),
                        lambda: self.submit("restore_image"), reason)

    # ---- Workflows ----------------------------------------------------------------------

    def workflows(self):
        self.operation = "run_workflow"
        p = self.forms["run_workflow"]
        with layout.centred_column("##workflow-page", 1120.0):
            layout.page_header("ComfyUI workflow", "Run a ComfyUI workflow saved as JSON (API or editor format) or "
                               "embedded in a PNG. Inspect it first to edit its inputs.")
            with layout.card("##workflow-file", "Workflow"):
                with layout.form("##workflow-form") as table:
                    if table:
                        layout.row("Workflow JSON or PNG")
                        previous = p.get("file", "")
                        p["file"] = layout.path_input("workflow-file", previous, lambda: dialog(
                            "askopenfilename", filetypes=[("Workflow", "*.json *.png"), ("All files", "*.*")]),
                            "Path to a .json or .png file")
                        if previous != p["file"]:
                            self.inspection = {}
                            p["overrides"], p["uploads"] = [], []
                            p.pop("graph", None)
                        self.field("run_workflow", "timeout")
                cyui.space(6.0)
                ready = bool(p.get("file") or p.get("graph"))
                with cyui.scoped_disabled(bool(self.active) or not ready):
                    if cyui.icon_text_button(layout.glyph("search"), label("Inspect workflow")):
                        data = {key: val for key, val in self.payload(self.operation).items() if key in ("profile", "file", "graph")}
                        self.submit("inspect_workflow", data)
                imgui.same_line()
                imgui.begin_group()
                self.run_button("run_workflow", layout.with_icon("play", tr("Run workflow")), lambda: self.submit("run_workflow"),
                                "" if ready else tr("Choose a workflow file."), layout.dp(260.0))
                imgui.end_group()
                if self.busy("inspect_workflow"):
                    cyui.space(4.0)
                    cyui.progress_bar(-1.0)
            if self.inspection.get("missingNodes"):
                cyui.callout("error", tr("Missing nodes") + " · " + ", ".join(self.inspection["missingNodes"]))
                cyui.space(8.0)
            fields = self.inspection.get("editableInputs", [])
            if not fields:
                if self.inspection:
                    cyui.callout("info", tr("This workflow exposes no editable inputs."))
                else:
                    cyui.empty_state(tr("No workflow inspected"), tr("Inspect a workflow to list and edit its inputs."),
                                     layout.glyph("connect"))
                self.results_card("run_workflow")
                return
            with layout.card("##inputs", tr("Editable inputs") + f" · {len(fields)}"):
                _, self.input_filter = cyui.search_field("##input-filter", self.input_filter, tr("Filter inputs"), -FLT_MIN)
                cyui.space(4.0)
                self.workflow_inputs(p, fields)
            self.results_card("run_workflow")

    def workflow_inputs(self, p, fields):
        overrides = {(item["node"], item["input"]): item["value"] for item in p["overrides"]}
        uploads = {(item["node"], item["input"]): item["file"] for item in p["uploads"]}
        needle = self.input_filter.casefold().strip()
        flags = (imgui.TableFlags_.row_bg | imgui.TableFlags_.borders_inner_h | imgui.TableFlags_.sizing_stretch_prop
                 | imgui.TableFlags_.pad_outer_x)
        if imgui.begin_table("##workflow-inputs", 3, flags):
            imgui.table_setup_column(tr("Node"), imgui.TableColumnFlags_.width_stretch, 0.28)
            imgui.table_setup_column(tr("Input"), imgui.TableColumnFlags_.width_stretch, 0.22)
            imgui.table_setup_column(tr("Value"), imgui.TableColumnFlags_.width_stretch, 0.5)
            imgui.table_headers_row()
            for item in fields:
                node, field, starting = item["node"], item["input"], item["value"]
                key = (node, field)
                if needle and needle not in f"{node} {item['type']} {field}".casefold():
                    continue
                with cyui.scoped_id(node + "." + field):
                    imgui.table_next_row()
                    imgui.table_next_column()
                    imgui.align_text_to_frame_padding()
                    imgui.text_unformatted(item["type"])
                    imgui.same_line()
                    cyui.text_faint("#" + node)
                    imgui.table_next_column()
                    imgui.align_text_to_frame_padding()
                    imgui.text_unformatted(field)
                    if key in overrides or key in uploads:
                        imgui.same_line()
                        cyui.badge(tr("edited"), "accent")
                    imgui.table_next_column()
                    current = overrides.get(key, starting)
                    if field == "image" and item["type"] in ("LoadImage", "LoadImageMask"):
                        original = uploads.get(key, "")
                        path = layout.path_input("upload", original, lambda: dialog("askopenfilename", filetypes=IMAGE_TYPES),
                                                 "Upload a local image (optional)")
                        if path:
                            uploads[key] = path
                        elif original:
                            uploads.pop(key, None)
                    imgui.set_next_item_width(-FLT_MIN)
                    if isinstance(starting, bool):
                        changed, current = cyui.toggle_switch("##value", bool(current))
                    elif isinstance(starting, float):
                        changed, current = imgui.input_float("##value", float(current), format="%.6g")
                    else:
                        changed, entry = imgui.input_text("##value", str(current))
                        if changed:
                            try:
                                current = int(entry) if isinstance(starting, int) else entry
                            except ValueError:
                                changed = False
                    if changed:
                        if current == starting:
                            overrides.pop(key, None)
                        else:
                            overrides[key] = current
            imgui.end_table()
        p["overrides"] = [{"node": node, "input": field, "value": value} for (node, field), value in overrides.items()]
        p["uploads"] = [{"node": node, "input": field, "file": file} for (node, field), file in uploads.items()]

    def results_card(self, operation):
        if not (self.result_job and self.result_job["operationId"] == operation and self.results):
            return
        with layout.card("##results-" + operation, tr("Last results") + f" · {len(self.results)}"):
            for index, asset in enumerate(self.results):
                with cyui.scoped_id(index):
                    imgui.align_text_to_frame_padding()
                    imgui.text_unformatted(asset["name"])
                    if asset.get("width"):
                        imgui.same_line()
                        cyui.text_faint(f"{asset['width']} × {asset['height']}")
                    if asset["mimeType"].startswith("image/"):
                        imgui.same_line()
                        cyui.align_right(cyui.button_width(tr("Open in Studio")))
                        if cyui.button(label("Open in Studio"), "ghost"):
                            self.show_result(index)
                            self.page = "Studio"
            cyui.space(4.0)
            if cyui.icon_text_button(layout.glyph("export_file"), label("Export job files"), "outline"):
                self.export()

    # ---- Models -------------------------------------------------------------------------

    def model_library(self):
        layout.page_header("Models", "Models visible to the selected ComfyUI server, downloads and local files.")
        avail = imgui.get_content_region_avail()
        spacing = layout.dp(16.0)
        left = max(layout.dp(300.0), (avail.x - spacing) * 0.5)
        with layout.child("##installed", (left, 0.0)):
            self.installed_models()
        imgui.same_line(0.0, spacing)
        with layout.child("##model-actions", (0.0, 0.0)):
            self.download_card()
            with layout.card("##import", "Install a local model file"):
                self.model_import()
            with layout.section("hf", "Hugging Face access") as opened:
                if opened:
                    layout.hint(tr("Some models require a Hugging Face account and accepted terms. "
                                   "The token is kept for this session only and never saved."))
                    cyui.space(4.0)
                    with layout.form("##hf-form") as table:
                        if table:
                            layout.row("Hugging Face token")
                            self.hf_token = layout.text_input("hf-token", self.hf_token, "hf_…", password=True)
                    with cyui.scoped_disabled(not self.hf_token.strip()):
                        if cyui.button(label("Use token for this session")):
                            os.environ["IMAGESTUDIO_HF_TOKEN"] = self.hf_token.strip()
                            self.hf_token = ""
                            self.message = tr("Token set for this session")
                    imgui.same_line()
                    if cyui.button(label("Open Hugging Face token settings"), "ghost"):
                        webbrowser.open("https://huggingface.co/settings/tokens")

    def installed_models(self):
        current = self.inventory.get(self.profile, {})
        with layout.card("##installed-card", "Installed models"):
            if not current:
                cyui.callout("info", tr("Refresh the selected server to list its models."))
                cyui.space(6.0)
                with cyui.scoped_disabled(bool(self.active)):
                    if cyui.icon_text_button(layout.glyph("refresh"), label("Refresh models"), "primary"):
                        self.submit("inspect_backend")
                if self.busy("inspect_backend"):
                    cyui.space(4.0)
                    cyui.progress_bar(-1.0)
                return
            _, self.model_filter = cyui.search_field("##model-filter", self.model_filter, tr("Filter models"), -FLT_MIN)
            cyui.space(4.0)
            needle = self.model_filter.casefold().strip()
            shown = 0
            for category, entries in current.get("models", {}).items():
                names = [model["name"] for model in entries if not needle or needle in model["name"].casefold()]
                if not names:
                    continue
                shown += len(names)
                if needle:
                    imgui.set_next_item_open(True, imgui.Cond_.always)
                with layout.section("cat-" + category, category, count=len(names)) as opened:
                    if opened:
                        for name in names:
                            if imgui.selectable(name + "##" + category, False)[0]:
                                imgui.set_clipboard_text(name)
                                self.message = tr("Copied") + " · " + name
                            cyui.tooltip(tr("Click to copy the exact name"))
            if not shown:
                cyui.text_faint(tr("No model matches this filter."))

    def download_card(self):
        p = self.forms["download_model"]
        with layout.card("##download", "Download weights"):
            with layout.form("##download-form") as table:
                if table:
                    layout.row("Catalog")
                    before = self.catalog_choice
                    self.catalog_choice = layout.choose("catalog", before, [-1, *range(len(self.library))],
                                                        [tr("Custom URL"), *(item["name"] for item in self.library)])
                    selection = self.library[self.catalog_choice] if self.catalog_choice >= 0 else None
                    if before != self.catalog_choice:
                        p.clear()
                        p.update(selection["download"] if selection else {"category": "checkpoints", "filename": "", "url": ""})
                        p["accept_license"] = False
                    if selection:
                        layout.row("License")
                        imgui.align_text_to_frame_padding()
                        imgui.text_unformatted(selection["license"])
                        layout.row("Size")
                        imgui.align_text_to_frame_padding()
                        imgui.text_unformatted(str(selection["estimated"]))
                        layout.row("Destination")
                        imgui.align_text_to_frame_padding()
                        cyui.text_dim(p["category"] + " / " + p["filename"])
                    else:
                        layout.row("Model category")
                        p["category"] = layout.choose("category", p["category"], [key for key in CATEGORIES if key != "diffusers"])
                        layout.row("File name")
                        p["filename"] = layout.text_input("filename", p["filename"], "model.safetensors")
                        layout.row("Direct HTTPS URL")
                        p["url"] = layout.text_input("url", p["url"], "https://…")
                        layout.row("Expected SHA256", "Optional. The download is rejected when it does not match.")
                        p["sha256"] = layout.text_input("sha256", p.get("sha256", ""))
                        if not p["sha256"]:
                            p.pop("sha256")
                    layout.row("Provider terms")
                    _, p["accept_license"] = cyui.toggle_switch(label("I accept the provider terms"), bool(p.get("accept_license")))
            if selection := (self.library[self.catalog_choice] if self.catalog_choice >= 0 else None):
                if cyui.link_text(tr("Open model card and license")):
                    webbrowser.open(selection["source"])
            cyui.space(6.0)
            reason = "" if p.get("accept_license") else tr("Accept the provider terms first.")
            if not reason and not (p.get("filename") and p.get("url")):
                reason = tr("Enter a file name and a URL.")
            self.run_button("download_model", layout.with_icon("download", tr("Download / resume")),
                            lambda: self.submit("download_model"), reason)
            cyui.space(4.0)
            layout.hint(tr("Downloads go to the writable library. External servers manage their own model files."))

    def model_import(self):
        p = self.forms["import_model"]
        with layout.form("##import-form") as table:
            if table:
                layout.row("Model category")
                p["category"] = layout.choose("import-category", p["category"], [key for key in CATEGORIES if key != "diffusers"])
                layout.row("Model file")
                old = p.get("file", "")
                p["file"] = layout.path_input("import-file", old, lambda: dialog("askopenfilename"), "Path to the model file")
                if old != p["file"] and p["file"]:
                    p["filename"] = Path(p["file"]).name
                layout.row("File name")
                p["filename"] = layout.text_input("import-filename", p["filename"])
        cyui.space(6.0)
        self.run_button("import_model", layout.with_icon("import_file", tr("Install in library")),
                        lambda: self.submit("import_model"), "" if p["file"] else tr("Choose a model file."))

    # ---- LoRA training ------------------------------------------------------------------

    def training(self):
        self.operation = "train_lora"
        p = self.forms["train_lora"]
        layout.page_header("LoRA training", "Train an adapter from captioned images with an ImageStudio-launched "
                           "engine and the native ComfyUI training nodes.")
        avail = imgui.get_content_region_avail()
        spacing = layout.dp(16.0)
        left = max(layout.dp(320.0), min(layout.dp(560.0), (avail.x - spacing) * 0.45))
        with layout.child("##training-settings", (left, 0.0)):
            with layout.card("##base", "Base model"):
                self.models_form(p, "train")
            with layout.card("##training-parameters", "Training"):
                with layout.form("##training-form") as table:
                    if table:
                        for key in ("steps", "rank", "learning_rate", "batch_size", "grad_accumulation_steps", "optimizer",
                                    "training_dtype"):
                            self.field("train_lora", key)
                        self.seed_row("train_lora")
                        for key in ("gradient_checkpointing", "offloading"):
                            self.field("train_lora", key)
                        layout.row(FIELD_LABELS["existing_lora"], HELP["existing_lora"])
                        loras = self.options("loras")
                        p["existing_lora"] = layout.choose("existing-lora", p["existing_lora"], ["[None]", *loras],
                                                           [tr("None (new adapter)"), *loras]) if loras else \
                            layout.text_input("existing-lora", p["existing_lora"])
            with layout.section("training-memory", "Training memory and precision") as opened:
                if opened:
                    with layout.form("##training-memory-form") as table:
                        if table:
                            for key in ("checkpoint_depth", "lora_dtype", "loss_function", "bypass_mode",
                                        "quantized_backward", "timeout"):
                                self.field("train_lora", key)
        imgui.same_line(0.0, spacing)
        with layout.child("##dataset-column", (0.0, 0.0), scroll=False):
            footer = layout.dp(38.0) + layout.dp(30.0) + (imgui.get_text_line_height_with_spacing() * 2.5
                                                          if self.profile not in ("managed", "existing") else 0.0)
            with layout.child("##dataset-scroll", (0.0, -footer)):
                self.dataset(p)
                self.trained_results()
            cyui.divider(5.0)
            if self.profile not in ("managed", "existing"):
                cyui.callout("warning", tr("Training requires an ImageStudio installation or an installed ComfyUI as backend."))
                cyui.space(4.0)
            reason = ""
            if self.profile not in ("managed", "existing"):
                reason = tr("Select a local backend.")
            elif not p["dataset"]:
                reason = tr("Add training images first.")
            elif self.missing_models(p):
                reason = tr("Select a model:") + " " + ", ".join(tr(name) for name in self.missing_models(p))
            self.run_button("train_lora", layout.with_icon("play", tr("Train LoRA")), lambda: self.submit("train_lora"), reason)

    def dataset(self, p):
        with layout.card("##dataset", tr("Dataset") + f" · {len(p['dataset'])} / 256"):
            with cyui.scoped_disabled(len(p["dataset"]) >= 256):
                if cyui.icon_text_button(layout.glyph("add"), label("Add training images"), "outline"):
                    files = dialog("askopenfilenames", filetypes=[(tr("Images"), "*.png *.jpg *.jpeg *.webp")]) or ()
                    for file in list(files)[:max(0, 256 - len(p["dataset"]))]:
                        captions = Path(file).with_suffix(".txt")
                        caption = ""
                        if captions.is_file():
                            with captions.open(encoding="utf-8-sig") as text:
                                caption = text.read(2000)
                        p["dataset"].append({"image": file, "caption": caption})
            if p["dataset"]:
                imgui.same_line()
                if cyui.button(label("Remove all"), "ghost"):
                    p["dataset"].clear()
            cyui.space(4.0)
            layout.hint(tr("A .txt file next to an image with the same name is used as its caption."))
            cyui.space(6.0)
            if not p["dataset"]:
                cyui.space(20.0)
                cyui.text_faint(tr("No training images yet."))
                cyui.space(20.0)
                return
            removed = None
            for index, row in enumerate(p["dataset"]):
                with cyui.scoped_id(index):
                    if index:
                        cyui.divider(3.0)
                    imgui.align_text_to_frame_padding()
                    with cyui.scoped_font(cyui.bold_font(), 0.95):
                        imgui.text_unformatted(Path(row["image"]).name)
                    cyui.tooltip(row["image"])
                    imgui.same_line()
                    cyui.align_right(imgui.get_frame_height())
                    if cyui.icon_button(layout.glyph("trash") or "x", tr("Remove")):
                        removed = index
                    imgui.set_next_item_width(-FLT_MIN)
                    _, row["caption"] = imgui.input_text_with_hint("##caption", tr("Caption"), row["caption"])
            if removed is not None:
                p["dataset"].pop(removed)

    def trained_results(self):
        if not (self.result_job and self.result_job["operationId"] == "train_lora"):
            return
        with layout.card("##trained", "Trained adapters", "success"):
            for index, asset in enumerate(self.results):
                if not asset["file"].endswith(".safetensors"):
                    continue
                with cyui.scoped_id(index):
                    imgui.align_text_to_frame_padding()
                    imgui.text_unformatted(asset["name"])
                    imgui.same_line()
                    cyui.align_right(cyui.button_width(tr("Add to library")))
                    with cyui.scoped_disabled(bool(self.active)):
                        if cyui.button(label("Add to library"), "outline"):
                            self.submit("import_model", {"file": asset["file"], "category": "loras", "filename": asset["name"]})
            cyui.space(4.0)
            if cyui.icon_text_button(layout.glyph("export_file"), label("Export job files"), "ghost"):
                self.export()

    def export(self):
        if not self.result_job:
            return
        target = dialog("askdirectory")
        if target:
            self.runtime.export_job(self.actor, self.result_job["jobId"], target)
            self.message = tr("Job files exported to") + " " + target

    # ---- Options ------------------------------------------------------------------------

    def preferences_panel(self):
        avail = imgui.get_content_region_avail()
        with layout.child("##options-nav", (layout.dp(220.0), 0.0)):
            cyui.heading(tr("Options"), 1)
            cyui.space(8.0)
            for key, icon in OPTION_SECTIONS:
                if cyui.sidebar_item(layout.glyph(icon), tr(key) + "##opt-" + key, self.options_section == key):
                    self.options_section = key
            from help_docs import draw_button
            draw_button("", preferences.values["language"], tr)
        imgui.same_line(0.0, layout.dp(18.0))
        with layout.child("##options-content", (0.0, 0.0)):
            with layout.centred_column("##options-column", 880.0):
                section = self.options_section
                cyui.heading(tr(section), 2)
                if section in SAVED_SECTIONS:
                    dirty = self.config != self.saved_config
                    labels = [tr("Save settings"), tr("Revert")]
                    imgui.same_line()
                    cyui.align_right(layout.button_row_width(labels) + (layout.dp(130.0) if dirty else 0.0))
                    if dirty:
                        cyui.badge(tr("Unsaved changes"), "warning")
                        imgui.same_line()
                    with cyui.scoped_disabled(not dirty):
                        if cyui.button(label("Revert"), "ghost"):
                            self.config = copy.deepcopy(self.saved_config)
                        imgui.same_line()
                    with cyui.scoped_disabled(not dirty or bool(self.active)):
                        if cyui.primary_button(label("Save settings")):
                            self.save_settings()
                cyui.space(8.0)
                {
                    "Connections": self.connections_section, "Model folders": self.folders_section,
                    "Memory": self.memory_section, "MCP": self.mcp, "Interface": self.interface_section,
                    "Configurations": self.configurations_section, "Installation storage": self.storage_section,
                    "Updates": self.updates_section, "Licenses": self.licenses_section,
                }[section]()

    def save_settings(self):
        config = self.config
        try:
            for row in config["profiles"].values():
                if row["url"]:
                    row["url"] = endpoint(row["url"])
            if config["device"].strip() and not config["device"].strip().isdigit():
                raise ValueError(tr("The device index must be a nonnegative integer."))
            if not config["models"].strip() or not Path(config["models"]).expanduser().is_absolute():
                raise ValueError(tr("Choose an absolute writable model directory."))
            # Jobs record shared-model references in the same file while the UI is open: keep theirs.
            disk = read()
            if "sharedModelReferences" in disk:
                config["sharedModelReferences"] = disk["sharedModelReferences"]
            save(config)
        except (OSError, ValueError) as exc:
            self.error = str(exc)
            return
        self.saved_config = copy.deepcopy(config)
        self.profile = config["profile"]
        self.inventory.clear()
        self.message = tr("Settings saved")

    def connections_section(self):
        config = self.config
        with layout.card("##default-backend"):
            with layout.form("##default-form") as table:
                if table:
                    layout.row("Default backend", "Used when ImageStudio starts and for AI clients that omit a profile.")
                    config["profile"] = layout.choose("default-backend", config["profile"], list(PROFILE_NAMES),
                                                      [tr(value) for value in PROFILE_NAMES.values()])
        with layout.card("##existing", "Installed ComfyUI"):
            layout.hint(tr("Reuse a ComfyUI installation already present on this machine."))
            cyui.space(4.0)
            with layout.form("##existing-form") as table:
                if table:
                    layout.row("ComfyUI main.py")
                    config["main"] = layout.path_input("main", config["main"], lambda: dialog(
                        "askopenfilename", filetypes=[("main.py", "main.py"), ("Python", "*.py")]))
                    layout.row("ComfyUI Python")
                    config["python"] = layout.path_input("python", config["python"], lambda: dialog("askopenfilename"))
                    layout.row("Load trusted custom nodes")
                    config["custom_nodes"] = layout.toggle("custom-nodes", config["custom_nodes"])
        for key in ("local", "remote"):
            with cyui.scoped_id(key), layout.card("##server", PROFILE_NAMES[key]):
                row = config["profiles"][key]
                with layout.form("##server-form") as table:
                    if table:
                        layout.row("ComfyUI base URL")
                        row["url"] = layout.text_input("url", row["url"], "http://127.0.0.1:8188")
                        layout.row("Prompt-specific cancellation", "Enable when the server supports cancelling a single prompt.")
                        row["targeted_interrupt"] = layout.toggle("interrupt", row["targeted_interrupt"])
                        layout.row("Server bearer token", "Kept for this session only and never saved.")
                        button = cyui.button_width(tr("Use")) + layout.dp(8.0)
                        imgui.set_next_item_width(imgui.get_content_region_avail().x - button - imgui.get_style().item_spacing.x)
                        self.server_token[key] = imgui.input_text_with_hint("##token", tr("Optional"), self.server_token[key],
                                                                            imgui.InputTextFlags_.password)[1]
                        imgui.same_line()
                        with cyui.scoped_disabled(not self.server_token[key].strip()):
                            if cyui.button(label("Use"), size=(button, 0.0)):
                                os.environ["IMAGESTUDIO_COMFY_TOKEN_" + key.upper()] = self.server_token[key].strip()
                                self.server_token[key] = ""
                                self.message = tr("Token set for this session")
        with layout.card("##managed", "ImageStudio installation"):
            layout.hint(tr("Install a private ComfyUI managed by ImageStudio. Git is required."))
            cyui.space(4.0)
            with layout.form("##managed-form") as table:
                if table:
                    self.field("install_engine", "compute", "Compute")
            cyui.space(4.0)
            self.run_button("install_engine", layout.with_icon("download", tr("Install / resume ComfyUI")),
                            lambda: self.submit("install_engine"))

    def folders_section(self):
        config = self.config
        with layout.card("##library", "Writable library"):
            layout.hint(tr("Downloads and installed files go here."))
            cyui.space(4.0)
            with layout.form("##library-form") as table:
                if table:
                    layout.row("Folder")
                    config["models"] = layout.path_input("models", config["models"], lambda: dialog("askdirectory"))
        with layout.card("##search", "Search folders"):
            layout.hint(tr("Search folders are referenced in place by engines launched here. Nothing is moved."))
            cyui.space(4.0)
            removed = None
            if config["roots"]:
                flags = imgui.TableFlags_.row_bg | imgui.TableFlags_.borders_inner_h | imgui.TableFlags_.pad_outer_x
                if imgui.begin_table("##roots", 3, flags):
                    imgui.table_setup_column(tr("Type"), imgui.TableColumnFlags_.width_fixed, layout.dp(170.0))
                    imgui.table_setup_column(tr("Folder"), imgui.TableColumnFlags_.width_stretch)
                    imgui.table_setup_column("##remove", imgui.TableColumnFlags_.width_fixed, imgui.get_frame_height())
                    imgui.table_headers_row()
                    for index, root in enumerate(config["roots"]):
                        with cyui.scoped_id(index):
                            imgui.table_next_row()
                            imgui.table_next_column()
                            imgui.align_text_to_frame_padding()
                            cyui.badge(tr("ComfyUI library") if root["category"] == "library" else root["category"])
                            imgui.table_next_column()
                            imgui.align_text_to_frame_padding()
                            missing = not Path(root["path"]).is_dir()
                            if missing:
                                layout.tone_text("warning", root["path"])
                                cyui.tooltip(tr("This folder is not available."))
                            else:
                                imgui.text_unformatted(root["path"])
                            imgui.table_next_column()
                            if cyui.icon_button(layout.glyph("trash") or "x", tr("Remove")):
                                removed = index
                    imgui.end_table()
            else:
                cyui.text_faint(tr("No search folder yet."))
            if removed is not None:
                config["roots"].pop(removed)
            cyui.divider(6.0)
            layout.group_label("Add a folder")
            with layout.form("##add-root") as table:
                if table:
                    layout.row("Folder type")
                    self.root_type = layout.choose("root-type", self.root_type, ["library", *CATEGORIES],
                                                   [tr("ComfyUI models library"), *CATEGORIES])
                    layout.row("Existing folder")
                    self.root_draft = layout.path_input("root", self.root_draft, lambda: dialog("askdirectory"))
            with cyui.scoped_disabled(not self.root_draft.strip()):
                if cyui.icon_text_button(layout.glyph("add"), label("Add search folder"), "outline"):
                    directory = Path(self.root_draft).expanduser()
                    if not directory.is_dir():
                        self.error = tr("Choose an existing folder.")
                    else:
                        record = {"path": str(directory.resolve()), "category": self.root_type}
                        if record not in config["roots"]:
                            config["roots"].append(record)
                        self.root_draft = ""

    def memory_section(self):
        config = self.config
        with layout.card("##memory", "RAM and VRAM"):
            with layout.form("##memory-form") as table:
                if table:
                    layout.row("Memory profile")
                    config["memory"] = layout.choose("memory", config["memory"], ["balanced", "performance", "low", "minimum", "cpu"],
                                                     [tr("Balanced"), tr("Performance"), tr("Low VRAM"), tr("Minimum VRAM"), "CPU"])
                    if config["memory"] != "cpu":
                        layout.row("Reserved VRAM (GiB)", "Memory kept free for the system and other applications.")
                        _, value = cyui.slider_bar("##reserve", float(config["reserve"]), 0.0, 32.0, "%.1f GiB", -FLT_MIN)
                        config["reserve"] = round(value * 4) / 4
                        layout.row("Existing installation accelerator")
                        config["accelerator"] = layout.choose("accelerator", config["accelerator"], ["auto", "directml"],
                                                              [tr("Auto"), "DirectML"])
                        directml = config["accelerator"] == "directml" and config["profile"] == "existing"
                        layout.row("DirectML device index" if directml else "CUDA device index")
                        config["device"] = layout.text_input("device", config["device"], "Default device")
                    layout.row("Unload weights after every job", "Keeps VRAM free between jobs; turn off to keep models loaded.")
                    config["release"] = layout.toggle("release", config["release"])
        with layout.card("##engine-actions", "Engine"):
            layout.hint(tr("Free the memory held by the selected backend, or stop the engine ImageStudio launched."))
            cyui.space(4.0)
            with cyui.scoped_disabled(bool(self.active)):
                if cyui.button(label("Release memory"), "outline"):
                    self.submit("release_memory", {"profile": self.profile})
                if self.profile in ("managed", "existing"):
                    imgui.same_line()
                    if cyui.button(label("Stop owned engine"), "danger"):
                        self.submit("release_memory", {"profile": self.profile, "stop": True})

    def mcp(self):
        with layout.card("##mcp", "Local MCP service"):
            layout.hint(tr("Lets AI clients drive this ImageStudio. The service shares the desktop runtime and job queue."))
            cyui.space(6.0)
            p = cyui.palette()
            imgui.align_text_to_frame_padding()
            cyui.status_dot(p.success if self.http else p.textFaint)
            imgui.same_line()
            imgui.text_unformatted(tr("Running") if self.http else tr("Stopped"))
            cyui.space(4.0)
            if not self.http:
                if cyui.icon_text_button(layout.glyph("play"), label("Start local MCP service"), "primary"):
                    from mcp_documentation import mcp_options
                    self.http = make_server(self.runtime, access_profile="free", **mcp_options())
                return
            with layout.form("##mcp-form") as table:
                if table:
                    layout.row("Address")
                    button = imgui.get_frame_height() + layout.dp(2.0)
                    imgui.set_next_item_width(imgui.get_content_region_avail().x - button - imgui.get_style().item_spacing.x)
                    imgui.input_text("##mcp-url", self.http.mcp_url, imgui.InputTextFlags_.read_only)
                    imgui.same_line()
                    if cyui.icon_button(layout.glyph("copy") or "C", tr("Copy MCP URL")):
                        imgui.set_clipboard_text(self.http.mcp_url)
                        self.message = tr("Copied")
            cyui.space(4.0)
            if cyui.icon_text_button(layout.glyph("stop"), label("Stop MCP service"), "danger"):
                self.http.server_close()
                self.http = None

    def interface_section(self):
        values = preferences.values
        names = [(key, name) for key, name, _, _ in cyui.THEMES]
        densities = ["compact", "comfortable"]
        language, theme = values["language"], theme_key(values["theme"])
        index, scale = densities.index(values.get("density", "comfortable")), values["font_scale"]
        with layout.card("##interface", "Appearance and language"):
            with layout.form("##interface-form") as table:
                if table:
                    layout.row("Language")
                    language = layout.choose("language", values["language"], ["en", "fr"], ["English", "Français"])
                    layout.row("Theme")
                    theme = layout.choose("theme", theme_key(values["theme"]), [key for key, _ in names],
                                          [tr(name) for _, name in names])
                    layout.row("Density")
                    _, index = cyui.segmented("##density", [tr("Compact"), tr("Comfortable")],
                                              densities.index(values.get("density", "comfortable")), -1.0)
                    layout.row("Text size")
                    _, scale = cyui.slider_bar("##font-scale", float(values["font_scale"]), 0.8, 1.6, "%.2f×", -FLT_MIN)
            changed = (language != values["language"] or theme != theme_key(values["theme"])
                       or densities[index] != values.get("density", "comfortable")
                       or abs(scale - values["font_scale"]) > 1e-4)
            if changed:
                values.update(language=language, theme=theme, density=densities[index], font_scale=round(scale, 2))
                preferences.save()
            cyui.space(4.0)
            if cyui.button(label("Reset interface preferences"), "ghost"):
                from ui_common import DEFAULTS
                preferences.values = dict(DEFAULTS)
                preferences.save()
            layout.hint(tr("Preferences are saved for this Tool. Model settings and files are not changed."))

    def configurations_section(self):
        from ui_common import current_recipe, load_current
        values = preferences.values
        with layout.card("##config-autosave", "Autosave"):
            with layout.form("##autosave-form") as table:
                if table:
                    layout.row("Autosave on generation")
                    enabled = layout.toggle("autosave", values.get("autosave_generation"))
                    if enabled != values.get("autosave_generation"):
                        values["autosave_generation"] = enabled
                        preferences.save()
            layout.hint(tr("Autosaves contain the exact submitted parameters and can be replayed by an AI."))
        with layout.card("##config-save", "Save the current settings"):
            layout.hint(tr("Saves the settings of the current page as versioned JSON. Secrets are excluded.") + "  "
                        + tr("Current page") + ": " + tr(OPERATION_NAMES.get(self.operation, self.operation)))
            cyui.space(4.0)
            with layout.form("##config-save-form") as table:
                if table:
                    layout.row("Configuration name")
                    self.configuration_name = layout.text_input("config-name", self.configuration_name)
            if cyui.icon_text_button(layout.glyph("save"), label("Save configuration"), "outline"):
                try:
                    name = re.sub(r"[^A-Za-z0-9_.-]+", "_", self.configuration_name).strip(".") or "configuration"
                    path = DATA / "configurations" / (name + "-" + uuid.uuid4().hex[:8] + ".json")
                    save_recipe(path, current_recipe())
                    self.configuration_path = str(path)
                    self.message = tr("Configuration saved: ") + path.name
                except Exception as exc:
                    self.error = tr("Configuration save failed: ") + str(exc)
        with layout.card("##config-load", "Load a configuration"):
            layout.hint(tr("Loading never starts generation. Review the settings before generating."))
            cyui.space(4.0)
            with layout.form("##config-load-form") as table:
                if table:
                    layout.row("Configuration file")
                    self.configuration_path = layout.path_input("config-path", self.configuration_path, lambda: dialog(
                        "askopenfilename", initialdir=str(DATA / "configurations"), filetypes=[("JSON", "*.json")]))
            with cyui.scoped_disabled(not self.configuration_path.strip()):
                if cyui.icon_text_button(layout.glyph("open_file"), label("Load configuration"), "outline"):
                    try:
                        load_current(self.configuration_path)
                        self.message = tr("Configuration loaded. Review the settings before generating.")
                    except Exception as exc:
                        self.error = tr("Configuration load failed: ") + str(exc)

    def storage_section(self):
        from installation_ui import panel as installation_panel
        installation_panel(imgui, tr, label)

    def updates_section(self):
        from updates import draw
        with layout.card("##updates", "Application updates"):
            draw(self)

    def licenses_section(self):
        from ui_common import dependency_records, license_records
        layout.hint(tr("Application, engine and model licenses are separate. Missing information does not grant usage "
                       "rights. See the original license for its exact terms; translated interface labels are not a legal translation."))
        cyui.space(8.0)
        if self.licenses is None:
            self.licenses = license_records()
        with layout.card("##licenses", "Components"):
            self.license_table("##license-table", [(tr(item.get("kind", "Component")), str(item.get("name", "")),
                                                    str(item.get("license") or "Not declared"), item.get("url", ""))
                                                   for item in self.licenses])
        with layout.section("dependencies", "Installed dependencies") as opened:
            if opened:
                if self.dependencies is None:
                    self.dependencies = dependency_records()
                layout.hint(tr("License information comes from installed package metadata. A missing or incomplete "
                               "declaration must be checked with the publisher."))
                cyui.space(4.0)
                self.license_table("##dependency-table", [(item["version"], item["name"], item["license"], item["url"])
                                                          for item in self.dependencies], first=tr("Version"))

    def license_table(self, identifier, rows, first=None):
        flags = (imgui.TableFlags_.row_bg | imgui.TableFlags_.borders_inner_h | imgui.TableFlags_.sizing_stretch_prop
                 | imgui.TableFlags_.pad_outer_x)
        if not imgui.begin_table(identifier, 4, flags):
            return
        imgui.table_setup_column(first or tr("Kind"), imgui.TableColumnFlags_.width_stretch, 0.16)
        imgui.table_setup_column(tr("Name"), imgui.TableColumnFlags_.width_stretch, 0.36)
        imgui.table_setup_column(tr("License"), imgui.TableColumnFlags_.width_stretch, 0.36)
        imgui.table_setup_column("##link", imgui.TableColumnFlags_.width_fixed, imgui.get_frame_height())
        imgui.table_headers_row()
        for index, (kind, name, license_name, url) in enumerate(rows):
            with cyui.scoped_id(index):
                imgui.table_next_row()
                imgui.table_next_column()
                imgui.align_text_to_frame_padding()
                cyui.text_dim(kind)
                imgui.table_next_column()
                imgui.align_text_to_frame_padding()
                imgui.text_unformatted(name)
                imgui.table_next_column()
                imgui.align_text_to_frame_padding()
                imgui.push_text_wrap_pos(0.0)
                imgui.text_unformatted(tr(license_name) if license_name == "Not declared" else license_name)
                imgui.pop_text_wrap_pos()
                imgui.table_next_column()
                if isinstance(url, str) and url.startswith(("https://", "http://")):
                    if cyui.icon_button(layout.glyph("link") or "↗", tr("Open official page / license")):
                        webbrowser.open(url)
        imgui.end_table()

    # ---- Expert pages -------------------------------------------------------------------

    def advanced_page(self):
        layout.page_header("Advanced operations", "Every declared operation with its exact JSON parameters. "
                           "This takes precedence over the simplified forms.")
        self.advanced.draw_body()

    def log_page(self):
        layout.page_header("Application log", "Diagnostics of this application and of its jobs. Secrets are redacted.")
        journal.draw_body()

    # ---- Frame --------------------------------------------------------------------------

    def draw(self):
        self.frames += 1
        if self.frames == 1:
            wanted = next((arg.split("=", 1)[1] for arg in sys.argv if arg.startswith("--tab=")), "")
            if any(key == wanted for key, _, _ in PAGES):
                self.page = wanted
            section = next((arg.split("=", 1)[1] for arg in sys.argv if arg.startswith("--options=")), "")
            if any(key == section for key, _ in OPTION_SECTIONS):
                self.options_section = section
            sample = next((arg.split("=", 1)[1] for arg in sys.argv if arg.startswith("--preview=")), "")
            if sample:
                self.source.load(sample)
        journal.poll()
        self.poll()
        theme = (preferences.values["theme"], preferences.values["font_scale"], preferences.values["language"],
                 preferences.values.get("density", "comfortable"))
        if self.current_theme != theme:
            update_theme()
            self.current_theme = theme
        self.top_bar()
        self.status_bar()
        self.sidebar()
        self.workspace()
        cyui.render_notifications()

    def close(self):
        if self.http:
            self.http.server_close()
        self.source.close()
        self.preview.close()
        self.advanced.close()


def main():
    DATA.joinpath("settings").mkdir(parents=True, exist_ok=True)
    runner = hello_imgui.RunnerParams()
    runner.app_window_params.window_title = "CyTools_ImageStudio"
    runner.app_window_params.window_geometry.size = (1440, 900)
    runner.imgui_window_params.default_imgui_window_type = hello_imgui.DefaultImGuiWindowType.no_default_window
    runner.ini_filename = str(DATA / "settings/imgui.ini")
    runner.callbacks.load_additional_fonts = lambda: cyui.load_fonts(17, icons=True)
    runtime = create_runtime(DATA / "jobs")
    runtime.start()
    try:
        permissions = ("network", "filesystemExternal", "manageResources")
        actor = runtime.authenticate(runtime.create_client("ImageStudio desktop", permissions)["token"])
        session = runtime.create_session(actor, temporary=False)["sessionId"]
        studio = Studio(runtime, actor, session)
        journal.bind(runtime, actor)
        configure_generation(runtime, studio.capture, studio.restore)
        language = next((arg.split("=", 1)[1] for arg in sys.argv if arg.startswith("--language=")), "")
        if language in ("en", "fr"):
            preferences.values["language"] = language

        def frame():
            from help_docs import poll_shortcut

            studio.draw()
            poll_shortcut(studio.page, preferences.values["language"])
            if "--smoke-test" in sys.argv and studio.frames >= 12:
                runner.app_shall_exit = True

        runner.callbacks.show_gui = frame
        runner.callbacks.before_exit = studio.close
        hello_imgui.run(runner)
        if "--smoke-test" in sys.argv:
            from standalone_log import save_screenshot
            target = DATA / "reports" / (f"studio-{preferences.values['language']}.png")
            target.parent.mkdir(parents=True, exist_ok=True)
            save_screenshot(target, hello_imgui.final_app_window_screenshot())
    finally:
        while True:
            try:
                runtime.close(timeout=5)
                break
            except CyToolError as error:
                if error.code != "Busy":
                    raise
