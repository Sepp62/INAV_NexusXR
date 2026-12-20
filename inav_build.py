"""Verbindet PlatformIO mit dem CMake-Build von INAV.

Wird zweimal ausgefuehrt: als extra_script ersetzt die Datei das Build-Skript der
Plattform durch sich selbst, danach legt sie als Build-Skript die Ziele an.
"""
import glob
import json
import os
import re
import shlex
import shutil
import subprocess
import sys

from SCons.Script import COMMAND_LINE_TARGETS, AlwaysBuild, Default, DefaultEnvironment

env = DefaultEnvironment()

ROOT = env.subst("$PROJECT_DIR")
REPO = os.path.join(ROOT, "inav")
TARGET = env.GetProjectOption("custom_inav_target")
# Ordner unter src/main/target, nur noetig, wenn er anders heisst als das Target
TARGET_DIR = env.GetProjectOption("custom_inav_target_dir", TARGET)
BUILD = os.path.join(REPO, "build_%s" % TARGET)
JOBS = env.GetProjectOption("custom_jobs", "3")
NINJA_FILE = os.path.join(BUILD, "build.ninja")

os.environ["PATH"] = os.path.join(ROOT, "werkzeuge", "bin") + os.pathsep + os.environ["PATH"]


def run(*cmd):
    sys.stdout.flush()
    return subprocess.call(cmd, cwd=REPO)


def configure():
    if os.path.isfile(NINJA_FILE):
        return 0
    print("Erster Lauf: CMake wird eingerichtet ...")
    return run(
        "cmake", "-GNinja", "-S", REPO, "-B", BUILD,
        "-DCMAKE_PROJECT_INCLUDE=" + os.path.join(ROOT, "nur_ein_target.cmake"),
        "-DINAV_TARGET_DIR=" + TARGET_DIR,
    )


def build(target, source, env):
    if configure():
        return 1
    # damit "version" in der CLI immer das aktuelle Baudatum zeigt
    os.utime(os.path.join(REPO, "src", "main", "build", "version.c"))
    if run("ninja", "-C", BUILD, "-j", JOBS, TARGET):
        return 1

    branch = subprocess.run(
        ["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=REPO, capture_output=True, text=True
    ).stdout.strip()
    branch = re.sub(r"[^\w.-]", "_", branch) or "unbekannt"
    hexfiles = glob.glob(os.path.join(BUILD, "inav_*_%s.hex" % TARGET))
    if not hexfiles:
        print("Keine Hex-Datei gefunden")
        return 1
    newest = max(hexfiles, key=os.path.getmtime)
    out = os.path.join(ROOT, "firmware")
    os.makedirs(out, exist_ok=True)
    name = "%s_%s.hex" % (os.path.basename(newest)[:-4], branch)
    shutil.copy2(newest, os.path.join(out, name))
    print("\nFertig: firmware/%s" % name)
    return 0


def upload(target, source, env):
    print("Bitte die Hex-Datei aus dem Ordner 'firmware' mit dem INAV Configurator flashen.")
    print("Vorher alle Sensoren und den Empfaenger abstecken, sonst erscheint DFU nicht.")
    return 1


def load_intellisense():
    """Include-Pfade und Defines des Targets an VS Code weitergeben."""
    if configure():
        return
    cache = os.path.join(BUILD, "idedata_%s.json" % TARGET)
    if not os.path.isfile(cache) or os.path.getmtime(cache) < os.path.getmtime(NINJA_FILE):
        # erst in eine Datei, die Ausgabe enthaelt alle Compileraufrufe des Targets
        result = subprocess.run(
            ["ninja", "-C", BUILD, "--quiet", "-t", "compdb-targets", TARGET],
            cwd=REPO, capture_output=True, text=True,
        )
        data = json.loads(result.stdout[result.stdout.index("["):])
        entry = next(e for e in data if e["file"].endswith("src/main/fc/cli.c"))
        args = shlex.split(entry["command"])
        includes = [os.path.normpath(os.path.join(BUILD, a[2:])) for a in args if a.startswith("-I")]
        includes += [args[i + 1] for i, a in enumerate(args) if a == "-isystem"]
        info = {
            "cc": next(a for a in args if a.endswith("arm-none-eabi-gcc")),
            "includes": list(dict.fromkeys(includes)),
            "defines": [a[2:] for a in args if a.startswith("-D")],
            "flags": [a for a in args if a.startswith(("-mcpu", "-mthumb", "-mfloat", "-mfpu", "-std"))],
        }
        with open(cache, "w", encoding="utf8") as fp:
            json.dump(info, fp, indent=1)
    with open(cache, encoding="utf8") as fp:
        info = json.load(fp)
    env.Replace(
        CC=info["cc"], CXX=info["cc"].replace("-gcc", "-g++"), CPPPATH=info["includes"],
        CPPDEFINES=[tuple(d.split("=", 1)) if "=" in d else d for d in info["defines"]],
        CCFLAGS=info["flags"],
    )


if not env.get("INAV_HOOKED"):
    # erster Durchlauf (extra_script)
    if env.IsCleanTarget():
        if os.path.isfile(NINJA_FILE):
            run("ninja", "-C", BUILD, "-t", "clean", TARGET)
    else:
        env.Replace(INAV_HOOKED=True, BUILD_SCRIPT=os.path.join(ROOT, "inav_build.py"))
else:
    # zweiter Durchlauf (Build-Skript)
    if env.IsIntegrationDump():
        load_intellisense()
    env.Replace(UPLOAD_PROTOCOL="configurator")
    target = env.Alias("buildprog", None, build)
    AlwaysBuild(target)
    AlwaysBuild(env.Alias("upload", None, upload))
    Default(target)
