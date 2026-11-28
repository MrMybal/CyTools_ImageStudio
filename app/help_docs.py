"""Open the installed offline CyDoc reader from the application."""

from pathlib import Path
from urllib.parse import quote
import logging
import webbrowser

APP = Path(__file__).resolve().parent
ROUTES = {'Studio': 'guide-lisez-moi#generer-retoucher-et-entrainer', 'Models': 'installation#reutiliser-les-modeles-du-pc', 'Options': 'installation#choisir-comfyui', 'Workflows': 'guide-lisez-moi#generer-retoucher-et-entrainer', 'Restoration': 'guide-lisez-moi#restaurer-une-image-compressee', 'LoRA training': 'guide-lisez-moi#generer-retoucher-et-entrainer', 'Advanced operations': 'operations', 'Application log': 'troubleshooting#jobs'}
_last_error = ""


def help_url(workspace="", locale="en"):
    locale = "fr" if locale == "fr" else "en"
    page, _, section = ROUTES.get(workspace, "overview").partition("#")
    route = "/".join(quote(part, safe="") for part in (locale, page, section) if part)
    return (APP / "Documentation/Documentation.html").as_uri() + "#/" + route


def open_help(workspace="", locale="en"):
    global _last_error
    try:
        if not (APP / "Documentation/Documentation.html").is_file():
            raise FileNotFoundError("Local documentation is missing.")
        if not webbrowser.open(help_url(workspace, locale), new=2):
            raise RuntimeError("The default browser could not open the local manual.")
    except (OSError, RuntimeError) as error:
        _last_error = str(error)
        logging.getLogger(__name__).warning("CyDoc: %s", error)
        return False
    _last_error = ""
    return True


def poll_shortcut(workspace, locale):
    from imgui_bundle import imgui

    if imgui.is_key_pressed(imgui.Key.f1, False):
        open_help(workspace, locale)


def draw_button(workspace, locale, translate):
    from imgui_bundle import imgui

    if imgui.button(translate("Open local manual (F1)") + "###cydoc-help"):
        open_help(workspace, locale)
    if _last_error:
        imgui.text_wrapped(translate(_last_error))
