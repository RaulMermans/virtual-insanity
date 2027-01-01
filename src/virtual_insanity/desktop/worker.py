"""Trusted Docker templates for the visual worker. No model strings in argv."""

from __future__ import annotations

from pathlib import Path

IMAGE_NAME = "virtual-insanity-desktop:s6.1"
HOST_IMAGE_NAME = "virtual-insanity-desktop:host-s12"  # Dockerfile.host
SCREEN_WIDTH = 1024
SCREEN_HEIGHT = 768
WORKER_USER = "1000:1000"
ALLOWED_APPS = frozenset({"fixture", "editor", "galculator", "mousepad"})
ALLOWED_MISSIONS = frozenset(
    {"click", "type", "menu", "similar", "calc", "dialog", "workflow", "demo", "editor"}
)
ALLOWED_KEYS = frozenset(
    {
        "Return",
        "Tab",
        "Escape",
        "BackSpace",
        "Delete",
        "Up",
        "Down",
        "Left",
        "Right",
        "Home",
        "End",
        "space",
    }
)
TYPE_CHARSET = frozenset(chr(code) for code in range(32, 127))
FORBIDDEN_MOUNTS = (
    "/home",
    "/var/run/docker.sock",
    "/run/docker.sock",
    "/tmp/.X11-unix",
    "/run/user",
    "/dev/input",
)
DOCKERFILE_DIR = Path(__file__).resolve().parents[3] / "workers" / "desktop"


def validate_apps(apps: list[str]) -> tuple[str, ...]:
    cleaned: list[str] = []
    for item in apps:
        name = item.strip().lower()
        if name not in ALLOWED_APPS:
            raise ValueError(f"application {item!r} is not allowlisted")
        if name not in cleaned:
            cleaned.append(name)
    if not cleaned:
        cleaned = ["fixture"]
    return tuple(cleaned)


def validate_mission(name: str | None) -> str:
    value = (name or "click").strip().lower()
    if value not in ALLOWED_MISSIONS:
        raise ValueError("mission identifier is not allowlisted")
    return value


def validate_type_text(text: str) -> str:
    if not text or len(text) > 200:
        raise ValueError("typed text must be 1-200 characters")
    if any(char not in TYPE_CHARSET for char in text):
        raise ValueError("typed text contains disallowed characters")
    if any(token in text.lower() for token in ("$(", "`", "&&", "||", ";", "|", "\n")):
        raise ValueError("typed text looks like a shell payload")
    return text


def validate_key(name: str) -> str:
    if name not in ALLOWED_KEYS:
        raise ValueError("key is not allowlisted")
    return name


def docker_run_args(
    *,
    name: str,
    apps: tuple[str, ...],
    mission: str,
    layout_seed: int,
) -> list[str]:
    if not name.replace("-", "").replace("_", "").isalnum() or len(name) > 80:
        raise ValueError("container name is invalid")
    if layout_seed < 0 or layout_seed > 1_000_000:
        raise ValueError("layout seed is out of range")
    return [
        "docker",
        "run",
        "-d",
        "--name",
        name,
        "--network",
        "none",
        "--read-only",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges:true",
        "--user",
        WORKER_USER,
        "--cpus",
        "1.0",
        "--memory",
        "512m",
        "--pids-limit",
        "128",
        "--shm-size",
        "64m",
        "--tmpfs",
        "/tmp:rw,nosuid,nodev,size=67108864",
        "--tmpfs",
        "/home/viworker:rw,nosuid,nodev,uid=1000,gid=1000,size=67108864",
        "-e",
        f"VI_APPS={','.join(apps)}",
        "-e",
        f"VI_MISSION={mission}",
        "-e",
        f"VI_LAYOUT_SEED={layout_seed}",
        "-e",
        "DISPLAY=:99",
        "-e",
        "HOME=/home/viworker",
        "--label",
        "virtual-insanity.desktop=1",
        IMAGE_NAME,
    ]


def isolation_violations(args: list[str]) -> list[str]:
    joined = " ".join(args)
    problems: list[str] = []
    if "--privileged" in args:
        problems.append("privileged")
    if "--network" not in args or "none" not in args:
        problems.append("network")
    if "--cap-drop" not in args:
        problems.append("cap-drop")
    if "no-new-privileges:true" not in joined:
        problems.append("no-new-privileges")
    if "--read-only" not in args:
        problems.append("read-only")
    for index, token in enumerate(args[:-1]):
        if token in {"-v", "--volume", "--mount"}:
            spec = args[index + 1]
            for mount in FORBIDDEN_MOUNTS:
                if mount in spec:
                    problems.append(f"mount:{mount}")
            if spec.startswith("/home/") or spec.startswith("/home:"):
                problems.append("mount:/home")
        if token == "--device" and "/dev/input" in args[index + 1]:
            problems.append("input-device")
    return problems


def screenshot_argv() -> list[str]:
    return ["scrot", "-o", "/tmp/vi-obs.png"]


def click_argv(x: int, y: int) -> list[str]:
    # No --sync: it waits for the pointer to move, and hangs when it is already there.
    return ["xdotool", "mousemove", str(x), str(y), "click", "1"]


def type_argv(text: str) -> list[str]:
    return ["xdotool", "type", "--clearmodifiers", "--", validate_type_text(text)]


def key_argv(name: str) -> list[str]:
    return ["xdotool", "key", "--clearmodifiers", validate_key(name)]


def scroll_argv(direction: str, amount: int) -> list[str]:
    if direction not in {"up", "down"}:
        raise ValueError("scroll direction must be up or down")
    if amount < 1 or amount > 8:
        raise ValueError("scroll amount must be 1-8")
    button = "4" if direction == "up" else "5"
    return ["xdotool", "click", "--repeat", str(amount), "--delay", "20", button]
