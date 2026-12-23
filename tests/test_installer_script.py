import fnmatch
import re
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "installer" / "tabletale.iss"

ROOT_FILES = ["config.toml", "summary_prompt.md", "pyproject.toml", "uv.lock", "LICENSE", "README.md"]
LAUNCH = {"filename": "{app}\\python\\pythonw.exe", "parameters": "-m core.bootstrap",
          "workingdir": "{app}"}
SETUP_VALUES = {
    "appname": "Tabletale",
    "appid": "{{8F3C2A61-5D4E-4B7A-9C12-3E6F0A7B9D24}",
    "appversion": "{#AppVersion}",
    "apppublisher": "Tabletale contributors",
    "defaultdirname": "{autopf}\\Tabletale",
    "disabledirpage": "yes",
    "disableprogramgrouppage": "yes",
    "privilegesrequired": "lowest",
    "architecturesallowed": "x64compatible",
    "architecturesinstallin64bitmode": "x64compatible",
    "outputbasefilename": "Tabletale-Setup-{#AppVersion}",
    "uninstalldisplayname": "Tabletale",
}


def read_text():
    return SCRIPT.read_text(encoding="utf-8")


def sections(text):
    found, current = {}, None
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith((";", "#")):
            continue
        header = re.fullmatch(r"\[(\w+)\]", line)
        if header:
            current = header.group(1).lower()
            found.setdefault(current, [])
        elif current is not None:
            found[current].append(line)
    return found


def entry(line):
    parts, buf, quoted = [], "", False
    for ch in line:
        if ch == '"':
            quoted = not quoted
            buf += ch
        elif ch == ";" and not quoted:
            parts.append(buf)
            buf = ""
        else:
            buf += ch
    parts.append(buf)
    result = {}
    for part in parts:
        key, _, value = part.partition(":")
        result[key.strip().lower()] = value.strip().strip('"')
    return result


def entries(parsed, name):
    return [entry(line) for line in parsed.get(name, [])]


def flags_of(item):
    return set(item.get("flags", "").lower().replace(",", " ").split())


def test_setup_section_pins_identity_per_user_install_and_versioned_output_name():
    text = read_text()
    setup = {}
    for line in sections(text)["setup"]:
        key, _, value = line.partition("=")
        setup[key.strip().lower()] = value.strip()

    assert {key: setup.get(key) for key in SETUP_VALUES} == SETUP_VALUES
    assert "privilegesrequiredoverridesallowed" not in setup

    guard = re.search(r"^#ifndef AppVersion\s*$(.*?)^#endif", text, re.M | re.S)
    assert guard and re.search(r"^\s*#error\b", guard.group(1), re.M)

    assert text.isascii()
    for banned in ("dnd", "d&d", "dungeons"):
        assert banned not in text.lower()


def test_files_section_ships_exactly_the_app_python_and_six_root_files_without_caches():
    parsed = sections(read_text())
    files = entries(parsed, "files")

    pairs = sorted((f["source"], f["destdir"]) for f in files)
    expected = sorted([
        ("{#PythonDir}\\*", "{app}\\python"),
        ("..\\app\\*", "{app}\\app"),
        ("..\\core\\*", "{app}\\core"),
        *[(f"..\\{name}", "{app}") for name in ROOT_FILES],
    ])
    assert pairs == expected

    by_dest = {f["destdir"]: f for f in files if f["source"].endswith("\\*")}
    for dest in ("{app}\\python", "{app}\\app", "{app}\\core"):
        assert "recursesubdirs" in flags_of(by_dest[dest])
    for dest in ("{app}\\app", "{app}\\core"):
        patterns = [p.strip() for p in by_dest[dest].get("excludes", "").split(",")]
        assert any("__pycache__" in p for p in patterns)
        assert "*.pyc" in patterns

    missing = []
    for f in files:
        if f["source"].startswith("{#PythonDir}"):
            continue
        target = (SCRIPT.parent / f["source"].replace("\\", "/").removesuffix("/*")).resolve()
        if not target.exists():
            missing.append(f["source"])
    assert missing == []

    app_dir = REPO / "app"
    needed = sorted((app_dir / "assets" / "fonts").glob("*.ttf"))
    assert needed
    needed += [app_dir / "assets" / "images" / "chevron-down.png", app_dir / "assets" / "images" / "check.png",
               app_dir / "paste_guides.toml", app_dir / "assets" / "sounds" / "done-chime.wav"]
    patterns = [p.strip() for p in by_dest["{app}\\app"].get("excludes", "").split(",") if p.strip()]
    for path in needed:
        assert path.is_file()
        rel = path.relative_to(app_dir)
        names = [str(rel).replace("/", "\\"), *rel.parts]
        assert not [p for p in patterns if any(fnmatch.fnmatch(n, p) for n in names)], path

    for f in files:
        source = f["source"].lower()
        for word in ("config.local.toml", "tests", "tools", "scripts", ".venv", ".bat"):
            assert word not in source, f["source"]


def test_install_delete_clears_only_the_three_replaceable_folders_never_the_venv_or_cache():
    items = entries(sections(read_text()), "installdelete")

    assert sorted((i["type"], i["name"]) for i in items) == [
        ("filesandordirs", "{app}\\app"),
        ("filesandordirs", "{app}\\core"),
        ("filesandordirs", "{app}\\python"),
    ]
    for item in items:
        assert ".venv" not in item["name"]
        assert ".uv-cache" not in item["name"]
        assert item["name"] != "{app}"


def icons_by_name():
    icons = entries(sections(read_text()), "icons")
    assert sorted(i["name"] for i in icons) == ["{autodesktop}\\Tabletale", "{autoprograms}\\Tabletale"]
    by_name = {i["name"]: i for i in icons}
    return by_name["{autoprograms}\\Tabletale"], by_name["{autodesktop}\\Tabletale"]


def test_start_menu_desktop_and_post_install_entries_launch_the_bootstrap_with_pythonw():
    parsed = sections(read_text())
    start_menu, desktop = icons_by_name()

    assert {k: start_menu.get(k) for k in LAUNCH} == LAUNCH
    assert "tasks" not in start_menu and "check" not in start_menu
    # "not FromApp": an update started by the app must not bring back a shortcut the user deleted
    assert desktop == {**start_menu, "name": "{autodesktop}\\Tabletale", "tasks": "desktopicon",
                       "check": "not FromApp"}

    tasks = entries(parsed, "tasks")
    assert len(tasks) == 1
    assert tasks[0]["name"] == "desktopicon"
    assert tasks[0]["description"] == "{cm:CreateDesktopIcon}"
    assert tasks[0]["groupdescription"] == "{cm:AdditionalIcons}"
    assert "unchecked" not in flags_of(tasks[0])

    runs = entries(parsed, "run")
    assert len(runs) == 2
    interactive = [r for r in runs if "postinstall" in flags_of(r)]
    relaunch = [r for r in runs if "postinstall" not in flags_of(r)]
    assert len(interactive) == 1 and len(relaunch) == 1
    assert {k: interactive[0].get(k) for k in LAUNCH} == LAUNCH
    assert {"postinstall", "nowait", "skipifsilent"} <= flags_of(interactive[0])
    assert "check" not in interactive[0]
    assert {k: relaunch[0].get(k) for k in LAUNCH} == LAUNCH
    assert {"nowait", "skipifnotsilent"} <= flags_of(relaunch[0])
    assert "skipifsilent" not in flags_of(relaunch[0])
    assert relaunch[0].get("check") == "FromApp"

    assert (REPO / "core" / "bootstrap.py").is_file()


def test_uninstall_removes_the_app_folder_and_asks_before_deleting_the_two_data_folders():
    text = read_text()
    parsed = sections(text)

    removed = [(i["type"], i["name"]) for i in entries(parsed, "uninstalldelete")]
    assert ("filesandordirs", "{app}") in removed
    downloads = ("filesandordirs", "{localappdata}\\Tabletale\\local-ai")
    emptied = ("dirifempty", "{localappdata}\\Tabletale")
    assert downloads in removed and emptied in removed
    assert removed.index(downloads) < removed.index(emptied)

    code = "\n".join(parsed["code"])
    for needle in ("{%USERPROFILE}\\Documents\\Tabletale",
                   "{%APPDATA|{%USERPROFILE}\\AppData\\Roaming}\\Tabletale",
                   "SuppressibleMsgBox", "MB_DEFBUTTON2", "IDNO", "UninstallSilent"):
        assert needle in code

    assert "registry" not in parsed
    lowered = text.lower()
    for banned in ("{userdocs}", "{commondocs}", "{commonappdata}", "hklm",
                   "hkey_local_machine", "dnd transcriber"):
        assert banned not in lowered


INSTALLED_ICON = "{app}\\app\\assets\\icon\\tabletale.ico"


def setup_values():
    setup = {}
    for line in sections(read_text())["setup"]:
        key, _, value = line.partition("=")
        setup[key.strip().lower()] = value.strip()
    return setup


def test_setup_and_uninstaller_icons_point_at_the_shipped_ico_and_the_build_tool_checks_the_same_file():
    from app import brand
    from tools import build_installer

    ico = REPO / "app" / "assets" / "icon" / "tabletale.ico"
    setup = setup_values()

    assert brand.ICON_DIR / brand.ICO_NAME == ico
    assert (SCRIPT.parent / setup["setupiconfile"].replace("\\", "/")).resolve() == ico
    assert ico.is_file()

    assert setup["uninstalldisplayicon"] == INSTALLED_ICON
    relative = setup["uninstalldisplayicon"].removeprefix("{app}\\app\\")
    assert REPO / "app" / relative.replace("\\", "/") == ico
    by_dest = {f["destdir"]: f for f in entries(sections(read_text()), "files") if f["source"].endswith("\\*")}
    patterns = [p.strip() for p in by_dest["{app}\\app"].get("excludes", "").split(",") if p.strip()]
    names = [relative, *relative.split("\\")]
    assert not [p for p in patterns if any(fnmatch.fnmatch(n, p) for n in names)]

    assert build_installer.ICON == ico.relative_to(REPO)


def test_both_shortcuts_carry_the_icon_and_the_same_app_user_model_id_the_app_sets():
    from app import brand

    for shortcut in icons_by_name():
        assert shortcut["iconfilename"] == INSTALLED_ICON
        assert shortcut["appusermodelid"] == brand.APP_USER_MODEL_ID == "Tabletale.App"
        assert {k: shortcut.get(k) for k in LAUNCH} == LAUNCH


def function_body(code, name):
    start = re.search(rf"^function {name}\b", code, re.M)
    assert start, name
    rest = code[start.end():]
    following = re.search(r"^(function|procedure) ", rest, re.M)
    return rest[:following.start()] if following else rest


def test_the_code_section_waits_for_the_running_app_mutex_before_installing_and_reads_the_fromapp_switch():
    from core.update_install import MUTEX_NAME

    code = "\n".join(sections(read_text())["code"])
    setup = function_body(code, "InitializeSetup")

    assert f"CheckForMutexes('{MUTEX_NAME}')" in setup
    assert "Sleep(" in setup
    assert re.search(r"(?<![A-Za-z])MsgBox\(", setup)
    assert "SuppressibleMsgBox" not in setup
    assert "{param:FROMAPP|0}" in function_body(code, "FromApp")
    assert "function InitializeSetup: Boolean" in code
    assert "function FromApp: Boolean" in code


def test_only_an_install_started_by_the_app_waits_for_the_mutex_and_a_manual_one_checks_once_and_says_so():
    code = "\n".join(sections(read_text())["code"])
    setup = function_body(code, "InitializeSetup")

    assert "FromApp" in setup
    assert setup.index("FromApp") < setup.index("Sleep(")
    assert setup.rindex("CheckForMutexes(") > setup.index("Sleep(")
    assert setup.index("MsgBox(") > setup.rindex("CheckForMutexes(")
