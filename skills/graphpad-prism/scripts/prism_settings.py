#!/usr/bin/env python3
"""The user's own defaults, and opening finished files.

    python prism_settings.py                                      # show the settings
    python prism_settings.py formats=png,pdf,prism png_dpi=600    # change some
    python prism_settings.py open_when_done=project prism_exe="C:/Program Files/GraphPad/Prism10"
    python prism_settings.py reset                                # back to the defaults

They are kept in %APPDATA%/PrismMCP/settings.json, outside the program folder, so an update keeps them.
"""

from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import json
import os
import subprocess
import sys
import time
import threading
from pathlib import Path
from typing import Any

PICTURES = ("png", "pdf", "emf", "eps", "tif", "jpg", "bmp", "wmf")
FORMATS = (*PICTURES, "prism")  # "prism": also save the project in the newer format of Prism 10 and 11
OPENABLE = ("pzfx", *FORMATS, "csv")
CHOICES = {"open_when_done": ("nothing", "project", "pictures", "folder"), "report_language": ("both", "en", "zh"), "png_dpi": (100, 300, 600, 1200),
           "keep_days": (0, 7, 30, 90), "keep_prism_open": (0, 2, 5, 10), "preview_in_chat": (True, False)}
DEFAULTS: dict[str, Any] = {
    "formats": ["png", "pdf"], "png_dpi": None, "output_folder": None, "open_when_done": "nothing", "programs": {}, "report_language": "en",
    "prism_exe": None, "keep_days": 0, "keep_prism_open": 5, "preview_in_chat": True,
}
#: Reference Prism build. Other versions may use different menu and control IDs.
TESTED = "10.1.2"
_KNOWN = [r"C:\Program Files\GraphPad\Prism10\prism10_EN.exe", r"C:\Program Files\GraphPad\Prism10\prism10_CN.exe",
          r"C:\Program Files\GraphPad\Prism11\prism11_EN.exe", r"C:\Program Files\GraphPad\Prism11\prism11_CN.exe"]


class SettingsError(ValueError):
    """A setting is not valid, or a file cannot be opened."""


def path() -> Path:
    own = os.environ.get("GP_SETTINGS")
    return Path(own) if own else Path(os.environ.get("APPDATA") or Path.home()) / "PrismMCP" / "settings.json"


def _program(value: Any, where: str) -> str:
    exe = Path(os.path.expandvars(str(value).strip().strip('"')))
    if not exe.is_absolute() or exe.suffix.lower() != ".exe" or not exe.is_file():
        raise SettingsError(f"{where} must be the full path of an existing .exe file, not {str(value)!r}.")
    return str(exe)


def version(exe: "str | Path") -> "str | None":
    """File version of a program, such as 10.1.2.324."""
    v = ctypes.WinDLL("version")
    size = v.GetFileVersionInfoSizeW(str(exe), None)
    if not size:
        return None
    data = ctypes.create_string_buffer(size)
    if not v.GetFileVersionInfoW(str(exe), 0, size, data):
        return None
    block, length = ctypes.c_void_p(), wt.UINT()
    if not v.VerQueryValueW(data, "\\", ctypes.byref(block), ctypes.byref(length)) or length.value < 16:
        return None
    ms, ls = (wt.DWORD * 4).from_address(block.value)[2:4]
    return f"{ms >> 16}.{ms & 0xFFFF}.{ls >> 16}.{ls & 0xFFFF}"


def _prism_in(folder: Path) -> "Path | None":
    """The Prism program of an installation folder; the English one first."""
    found = sorted((p for p in folder.glob("prism*.exe") if "update" not in p.name.lower()), key=lambda p: ("_en" not in p.name.lower(), p.name))
    return found[0] if found else None


def installed() -> list[dict[str, Any]]:
    """Every Prism program in the usual places, with version and language."""
    seen: dict[str, Path] = {}
    for base in (os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")):
        root = Path(base) / "GraphPad"
        for exe in (sorted(root.glob("*/prism*.exe")) if root.is_dir() else []):
            if "update" not in exe.name.lower():
                seen.setdefault(str(exe).lower(), exe)
    out = []
    for exe in seen.values():
        name = exe.stem.lower()
        out.append({"path": str(exe), "version": version(exe), "language": "Chinese" if name.endswith("_cn") else "English" if name.endswith("_en") else None})
    return sorted(out, key=lambda i: (not (i["version"] or "").startswith(TESTED), i["language"] != "English", i["path"]))


CHINESE = ("The Chinese-interface Prism (prism10_CN.exe) cannot be used: the tools find Prism's dialogs by their English titles. "
           "Choose the English program of the same installation (prism10_EN.exe); the projects are the same.")


def _prism_program(value: Any) -> str:
    target = Path(os.path.expandvars(str(value).strip().strip('"')))
    exe = _prism_in(target) if target.is_dir() else target
    if not target.is_absolute() or exe is None or not exe.is_file() or not exe.name.lower().startswith("prism") or exe.suffix.lower() != ".exe":
        raise SettingsError(f"prism_exe must be the full path of an installed Prism program (prism10_EN.exe or similar) or of its folder, not {str(value)!r}.")
    if exe.stem.lower().endswith("_cn"):
        raise SettingsError(CHINESE)
    return str(exe)


def find_prism() -> str:
    """The Prism to run: the one chosen in the settings, then GP_PRISM_EXE, then the usual places."""
    chosen = load()["prism_exe"]
    if chosen and Path(chosen).is_dir():  # a settings folder is also accepted
        chosen = str(_prism_in(Path(chosen)) or chosen)
    if chosen:
        if not Path(chosen).is_file():
            raise SettingsError(f"The Prism chosen in the settings is missing: {chosen}. Choose another one (prism_settings, prism_exe) or set it back to automatic (null).")
        if Path(chosen).stem.lower().endswith("_cn"):
            raise SettingsError(CHINESE)
        return chosen
    env = os.environ.get("GP_PRISM_EXE")
    for exe in ([env] if env else []) + _KNOWN:
        if exe and Path(exe).is_file():
            return exe
    found = [i for i in installed() if i["language"] != "Chinese"]
    if found:
        return found[0]["path"]
    if installed():
        raise SettingsError(CHINESE)
    # Installations outside Program Files register their ProgID but no App Path.
    if os.name == "nt":
        import winreg
        for prog in ("Prism10.Document", "Prism9.Document"):
            try:
                with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, prog + r"\CLSID") as key:
                    clsid = winreg.QueryValue(key, "")
                for sub in ("LocalServer", "LocalServer32"):
                    try:
                        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, rf"CLSID\{clsid}\{sub}") as key:
                            exe = winreg.QueryValue(key, "").strip('"').split('"')[0]
                        if Path(exe).is_file() and not Path(exe).stem.lower().endswith("_cn"):
                            return exe
                    except OSError:
                        continue
            except OSError:
                continue
    raise SettingsError("GraphPad Prism was not found. Choose its program or folder in the settings (prism_settings, prism_exe), or set GP_PRISM_EXE.")


def _checked(key: str, value: Any) -> Any:
    if key not in DEFAULTS:
        raise SettingsError(f"Unknown setting {key!r}. Settings: {', '.join(DEFAULTS)}.")
    if value is None:
        return DEFAULTS[key]
    if key == "formats":
        items = value.split(",") if isinstance(value, str) else value
        if not isinstance(items, (list, tuple)):
            raise SettingsError(f"formats must be a list of {', '.join(FORMATS)}.")
        names = [{"tiff": "tif", "jpeg": "jpg"}.get(f, f) for f in (str(i).strip().lower().lstrip(".") for i in items) if f]
        bad = [f for f in names if f not in FORMATS]
        if bad:
            extra = " The .pzfx project is always written." if "pzfx" in bad else ""
            raise SettingsError(f"formats: {', '.join(bad)} not possible. Choices: {', '.join(FORMATS)}.{extra}")
        return list(dict.fromkeys(names))
    if key == "programs":
        if not isinstance(value, dict):
            raise SettingsError('programs must be an object such as {"pdf": "C:/.../Acrobat.exe"}.')
        out = {}
        for kind, exe in value.items():
            kind = str(kind).lower().lstrip(".")
            if kind not in OPENABLE:
                raise SettingsError(f"programs: unknown file type {kind!r}. Choices: {', '.join(OPENABLE)}.")
            out[kind] = _program(exe, f"programs.{kind}") if exe else None
        return out
    if key == "prism_exe":
        return _prism_program(value) if str(value).strip() else None
    if key == "output_folder":
        if not str(value).strip():
            return None
        folder = Path(os.path.expandvars(str(value).strip())).expanduser()
        if not folder.is_absolute():
            raise SettingsError("output_folder must be a full path such as D:/figures.")
        return str(folder)
    if key == "preview_in_chat":
        if isinstance(value, str) and value.strip().lower() in ("true", "false"):
            value = value.strip().lower() == "true"
        if not isinstance(value, bool):
            raise SettingsError(f"preview_in_chat must be true or false, not {value!r}.")
        return value
    if key in ("png_dpi", "keep_days", "keep_prism_open") and isinstance(value, str) and value.isdigit():
        value = int(value)
    if value not in CHOICES[key] or isinstance(value, bool):
        raise SettingsError(f"{key} must be one of {', '.join(map(str, CHOICES[key]))}, not {value!r}.")
    return value


def _stored() -> dict[str, Any]:
    try:
        data = json.loads(path().read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise SettingsError(f"The settings file {path()} cannot be read ({exc}). Correct it, or reset the settings (prism_settings with reset=true).") from None
    if not isinstance(data, dict):
        raise SettingsError(f"The settings file {path()} must hold one JSON object. Correct it, or reset the settings.")
    return data


def load() -> dict[str, Any]:
    """All settings; those the user never set have their default."""
    out = dict(DEFAULTS)
    for key, value in _stored().items():
        if key == "programs" and isinstance(value, dict):  # a program may have been uninstalled; open_result will say so
            out[key] = {str(k): str(v) for k, v in value.items() if v}
            continue
        if key == "prism_exe":  # the same; find_prism says so
            out[key] = str(value) if value else None
            continue
        try:
            out[key] = _checked(key, value)
        except SettingsError as exc:
            raise SettingsError(f"{exc} (in {path()})") from None
    return out


def update(changes: dict[str, Any], reset: bool = False) -> dict[str, Any]:
    """Change settings; null sets one back to its default."""
    checked = {key: _checked(key, value) for key, value in changes.items()}
    data = {} if reset else _stored()
    for key, value in checked.items():
        if key == "programs" and changes[key] is not None:
            value = {k: v for k, v in {**(data.get(key) or {}), **value}.items() if v}
        data[key] = value
    data = {k: v for k, v in data.items() if v != DEFAULTS.get(k, object())}
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".tmp")
    part.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(part, target)
    return load()


def show(values: "dict[str, Any] | None" = None) -> dict[str, Any]:
    now = dict(values or load())
    now["png_dpi"] = now["png_dpi"] or "600 for create_graph and render_graph, 300 for the others"
    now["output_folder"] = now["output_folder"] or "renders, inside the program folder"
    now["prism_exe"] = now["prism_exe"] or "automatic"
    if not now["keep_days"]:
        now["keep_days"] = "0: old output folders are never moved"
    if not now["keep_prism_open"]:
        now["keep_prism_open"] = "0: Prism closes after every call"
    return {"settings": now, "file": str(path()), "choices": {"formats": list(FORMATS), **{k: list(v) for k, v in CHOICES.items()}, "programs": f"full path of an .exe for {', '.join(OPENABLE)}",
                                                        "prism_exe": installed()}, "tested_prism": TESTED, **_last_cleanup()}


def _last_cleanup() -> dict[str, Any]:
    try:
        import prism_cleanup

        last = prism_cleanup._state()
    except Exception:
        return {}
    return {"last_cleanup": {"time": time.strftime("%Y-%m-%d %H:%M", time.localtime(last["time"])), "moved": len(last.get("moved", [])), "kept": last.get("kept", [])}} if last.get("time") else {}


def note() -> str:
    """What an agent must know at the start of a session."""
    try:
        now = load()
    except SettingsError as exc:
        return f" Problem with the user's settings: {exc}"
    out = ""
    if now["open_when_done"] != "nothing":
        what = {"project": "the final .pzfx (or .prism) project", "pictures": "the final exported pictures", "folder": "the output folder"}[now["open_when_done"]]
        out += f" The user wants {what} opened: when everything is finished, and only then, call open_result once for each."
    languages = {"en": "English only", "zh": "Chinese only", "both": "English and Chinese"}
    out += f" Analysis report language: {languages[now['report_language']]}."
    return out


def _launch(target: Path, program: "str | None") -> None:
    """On the user's desktop: a new thread is there, the calling one may sit on the hidden desktop."""
    problem: list[OSError] = []

    def go() -> None:
        try:
            if not program:
                os.startfile(target)  # noqa: S606  the program Windows has for this type
                return
            quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL, "close_fds": True}
            try:  # so that it stays open when the CLI process ends
                subprocess.Popen([program, str(target)], creationflags=0x01000000, **quiet)
            except PermissionError:
                subprocess.Popen([program, str(target)], **quiet)
        except OSError as exc:
            problem.append(exc)

    thread = threading.Thread(target=go)
    thread.start()
    thread.join(30)
    if problem:
        raise SettingsError(f"Windows could not open {target}: {problem[0]}. Choose a program for this type with prism_settings (programs).")


def open_result(file: "str | Path", program: "str | None" = None) -> dict[str, Any]:
    """Open a finished file or folder for the user."""
    target = Path(file).resolve()
    if not target.exists():
        raise SettingsError(f"File not found: {target}")
    kind = target.suffix.lower().lstrip(".")
    if target.is_dir():
        if program:
            raise SettingsError("A folder is always opened in the Explorer.")
    elif kind not in OPENABLE:
        raise SettingsError(f"Only results can be opened ({', '.join(OPENABLE)}, folders), not {target.name}.")
    else:
        now = load()
        chosen = program or now["programs"].get(kind) or (now["prism_exe"] if kind in ("pzfx", "prism") else None)
        program = _program(chosen, "program") if chosen else None
    _launch(target, program)
    out: dict[str, Any] = {"ok": True, "opened": str(target), "with": program or "the program Windows uses for it"}
    if kind in ("pzfx", "prism"):
        out["note"] = "Prism is open on the user's screen now. Tools that need Prism for themselves refuse until the user closes it; tell the user."
    return out


def main(args: list[str]) -> int:
    changes: dict[str, Any] = {}
    reset = False
    try:
        for arg in args:
            key, equals, value = arg.partition("=")
            if arg == "reset":
                reset = True
            elif not equals:
                raise SettingsError(f"Write name=value, not {arg!r}.")
            elif key.startswith("programs."):
                changes.setdefault("programs", {})[key[9:]] = value or None
            else:
                changes[key] = value or None
        print(json.dumps(show(update(changes, reset) if args else None), ensure_ascii=False, indent=1))
    except SettingsError as exc:
        print(exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
