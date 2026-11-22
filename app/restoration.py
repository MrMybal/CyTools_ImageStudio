"""Build a portable ComfyUI image-restoration graph."""
from cytools_core import CyToolError
from graphs import Graph, choices

ADAPTIVE_NODE = "CyToolsAdaptiveUpscale"
MAX_EDGE = 16384
MAX_PIXELS = 96_000_000


def resolution(parameters, source):
    target = (parameters.get("width"), parameters.get("height"))
    if any(target) and not all(target):
        raise CyToolError("InvalidResolution", "Enter both output dimensions or use the scale factor.")
    dimensions = target if all(target) else tuple(max(1, round(side * parameters["scale"])) for side in source)
    if max(dimensions) > MAX_EDGE or dimensions[0] * dimensions[1] > MAX_PIXELS:
        raise CyToolError("InvalidResolution", "The requested output exceeds 16384 pixels per side or 96 megapixels.")
    return dimensions


def make_graph(parameters, info, source, uploaded, prefix):
    adaptive = ADAPTIVE_NODE in info and parameters["engine"] != "standard"
    if not adaptive and (parameters["engine"] == "adaptive" or parameters["tile_size"] != 0 or
                         parameters["precision"] != "auto" or parameters["device_output"] != "auto" or
                         parameters["overlap"] != 32 or parameters["memory_percent"] != 75):
        raise CyToolError("AdaptiveUpscalerMissing",
                          "Adaptive settings require CyToolsAdaptiveUpscale on the selected ComfyUI server.",
                          recoverable=True)
    if parameters["tile_size"] and (parameters["tile_size"] < 128 or parameters["overlap"] * 2 >= parameters["tile_size"]):
        raise CyToolError("InvalidTile", "Use at least 128 pixels per tile and overlap below half the tile size.")

    dimensions = resolution(parameters, source)
    models = choices(info, "UpscaleModelLoader", "model_name")
    used = [parameters.get(field) for field in ("deblock_model", "upscale_model", "enhance_model")]
    missing = [name for name in used if name and name not in models]
    if missing:
        raise CyToolError("MissingModel", "Select a model installed on this server: " + ", ".join(missing),
                          recoverable=True)
    if not any(used) and not parameters["sharpen"] and dimensions == source:
        raise CyToolError("NothingToRestore", "Choose a model, sharpen strength, or a different output size.")

    graph = Graph()
    image = graph.add("LoadImage", image=uploaded)
    node_kind = ADAPTIVE_NODE if adaptive else "ImageUpscaleWithModel"

    def model_pass(image, name, preserve_resolution):
        model = graph.add("UpscaleModelLoader", model_name=name)
        common = dict(image=image, upscale_model=model)
        if adaptive:
            common.update(tile_size=parameters["tile_size"], overlap=parameters["overlap"],
                          memory_percent=parameters["memory_percent"], precision=parameters["precision"],
                          output_device=parameters["device_output"], preserve_resolution=preserve_resolution)
        return graph.add(node_kind, **common)

    def resize(image, size):
        return graph.add("ImageScale", image=image, width=size[0], height=size[1],
                         upscale_method=parameters["resize_method"], crop="disabled")

    if parameters.get("deblock_model"):
        image = model_pass(image, parameters["deblock_model"], True)
        if not adaptive:
            image = resize(image, source)
    if parameters.get("upscale_model"):
        image = model_pass(image, parameters["upscale_model"], False)
    if parameters.get("upscale_model") or dimensions != source:
        image = resize(image, dimensions)
    if parameters.get("enhance_model"):
        image = model_pass(image, parameters["enhance_model"], True)
        if not adaptive:
            image = resize(image, dimensions)
    if parameters["sharpen"]:
        if min(dimensions) <= parameters["sharpen_radius"]:
            raise CyToolError("InvalidResolution", "The image must be wider and taller than the sharpen radius.")
        image = graph.add("ImageSharpen", image=image, sharpen_radius=parameters["sharpen_radius"],
                          sigma=parameters["sharpen_sigma"], alpha=parameters["sharpen"])
    graph.add("SaveImage", images=image, filename_prefix=prefix)
    return graph.nodes, dimensions, "adaptive" if adaptive and any(used) else "standard"
