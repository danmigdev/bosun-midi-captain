"""Run the real appliance installers offline with isolated files and fake OS tools."""
from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
import subprocess
from types import SimpleNamespace

import pytest


SOURCE = Path(__file__).resolve().parents[1]
# How long one installer run may take before it counts as hung. The installers
# start hundreds of short commands; under Git Bash on Windows each start costs
# about a tenth of a second, so a run takes about 25 s there (about 1 s on
# Linux) and went over the earlier 30 s whenever the computer was busy.
INSTALLER_TIMEOUT = 120


def shell_path(path: Path) -> str:
    value = path.resolve().as_posix()
    return f"/{value[0].lower()}{value[2:]}" if os.name == "nt" else value


FAKE_TOOL = r'''#!/usr/bin/env bash
set -eu
name="${0##*/}"
printf '%s' "$name" >> "$EVENT_LOG"
printf ' %s' "$@" >> "$EVENT_LOG"
printf '\n' >> "$EVENT_LOG"
safe_destination() {
    case "$1" in "$APPLIANCE_TEST_ROOT"/*) ;; *) echo 'unsafe test destination' >&2; exit 90;; esac
}
case "$name" in
usermod|chown|udevadm) ;;
apt-get)
    # An offline Pi: the lists stay as they are and the download fails.
    if [[ "${OFFLINE:-0}" == 1 && " $* " == *" --download-only "* ]]; then exit 100; fi
    if [[ "${BROKEN_DPKG:-0}" == 1 && " $* " == *" --no-download "* ]]; then exit 100; fi
    if [[ " $* " == *" --only-upgrade --no-download "* ]]; then
        printf '%s' "${CHROMIUM_CANDIDATE:-}" > "$APPLIANCE_TEST_ROOT/chromium-version"
    fi
    ;;
timeout) shift; exec "$@";;
dpkg)
    # Only `--compare-versions A lt B`; both are dotted numbers after the epoch.
    [[ "$1" == --compare-versions && "$3" == lt ]] || exit 97
    [[ "$2" != "$4" && "$(printf '%s\n%s\n' "$2" "$4" | sort -V | head -1)" == "$2" ]]
    ;;
dpkg-query)
    if [[ "$2" == '-f=${Version}' ]]; then
        if [[ -f "$APPLIANCE_TEST_ROOT/chromium-version" ]]; then
            cat "$APPLIANCE_TEST_ROOT/chromium-version"
        else
            printf '%s' "${CHROMIUM_VERSION:-}"
        fi
        exit 0
    fi
    if [[ "${PACKAGES_PRESENT:-0}" == 1 && "${!#}" != "${MISSING_PACKAGE:-}" ]]; then printf installed; fi
    ;;
id) [[ "${EXISTING_USER:-1}" == 1 || -f "$APPLIANCE_TEST_ROOT/user-created" ]];;
useradd) touch "$APPLIANCE_TEST_ROOT/user-created";;
getent) [[ "${2:-}" != seat ]];;
rsync)
    sources=()
    while (($#)); do
        case "$1" in --exclude) shift 2;; -*) shift;; *) sources+=("$1"); shift;; esac
    done
    destination="${sources[-1]}"
    safe_destination "$destination"
    mkdir -p "$destination"
    for ((i=0; i<${#sources[@]}-1; i++)); do
        source="${sources[i]}"
        if [[ "$source" == */ ]]; then
            cp -a "$source." "$destination/"
        else
            cp -a "$source" "$destination/"
        fi
    done
    ;;
install)
    destination="${!#}"
    safe_destination "$destination"
    if [[ "$1" == -d ]]; then
        mkdir -p "$destination"
    else
        source="${@: -2:1}"
        cp "$source" "$destination"
    fi
    ;;
picotool)
    echo 'installer attempted to access a Captain' >&2
    exit 99
    ;;
systemctl)
    if [[ "$1" == restart && "${2:-}" == bosun-kiosk.service ]]; then
        mkdir -p "$APPLIANCE_TEST_ROOT/system/var/lib/bosun-hub/chromium"
    fi
    if [[ "$1" == is-active && "${!#}" == "${FAIL_SERVICE:-}" ]]; then exit 3; fi
    if [[ "$1" == restart && "${2:-}" == "${FAIL_RESTART:-}" ]]; then exit 1; fi
    ;;
python3)
    # Quiet-boot configuration is covered by test_boot_splash.py; only fake
    # the picture renderer's outputs here.
    if [[ "$1" == */render.py ]]; then
        for picture in splash splash-45 splash-65 splash-80; do
            printf 'new %s\n' "$picture" > "$(dirname "$2")/$picture.bin"
        done
    fi
    ;;
stat) printf 'bosun\n';;
runuser) [[ "${PROFILE_WRITABLE:-1}" == 1 ]];;
*) echo 'unhandled fake command' >&2; exit 98;;
esac
'''


@pytest.fixture
def appliance(tmp_path):
    git_bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    bash = str(git_bash) if os.name == "nt" and git_bash.is_file() else shutil.which("bash")
    if not bash:
        pytest.skip("Bash is required to execute the appliance installer")
    checkout = tmp_path / "checkout"
    source = checkout / "tools/rpi-hub"
    source.mkdir(parents=True)
    system = tmp_path / "system"
    for path in ("etc/systemd/system", "etc/udev/rules.d", "opt", "var/lib"):
        (system / path).mkdir(parents=True, exist_ok=True)
    for filename in ("install.sh", "install-native-updater.sh"):
        script = (SOURCE / filename).read_text(encoding="utf-8")
        # Execute the installer logic, but give it a simulated root identity and
        # redirect every fixed installation destination into this temporary tree.
        script = script.replace("$EUID", "0")
        # Git Bash prepends /usr/bin when starting; put the interceptors first
        # inside each shell as well, including the nested updater installer.
        script = script.replace(
            "set -euo pipefail\n",
            f'set -euo pipefail\nexport PATH="{shell_path(tmp_path / "fake-bin")}:$PATH"\n',
            1,
        )
        for prefix in ("/opt/bosun-hub", "/etc/systemd/system", "/etc/udev/rules.d", "/var/lib/bosun-hub",
                       "/usr/local/libexec", "/usr/local/share", "/etc/bosun", "/proc/cpuinfo",
                       "/sys/class/rfkill"):
            script = script.replace(prefix, shell_path(system) + prefix)
        (source / filename).write_text(script, encoding="utf-8", newline="\n")
    shutil.copytree(SOURCE / "systemd", source / "systemd")
    shutil.copytree(SOURCE / "udev", source / "udev")
    shutil.copytree(SOURCE / "kiosk", source / "kiosk")
    shutil.copytree(SOURCE / "pi-update", source / "pi-update", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(SOURCE / "wifi", source / "wifi", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copytree(SOURCE / "hotspot", source / "hotspot")
    (source / "allowed_signers").write_text('bosun-release namespaces="bosun-pi-package" ssh-ed25519 AAAA test\n')
    (source / "bosun_hub").mkdir()
    (source / "bosun_hub/__main__.py").write_text("# installed module fixture\n")
    (source / "requirements.txt").write_text("# offline fixture\n")
    (source / "README.md").write_text("Offline installer fixture.\n")
    binary = tmp_path / "fake-bin"
    binary.mkdir()
    for name in (
        "apt-get", "id", "useradd", "getent", "usermod", "rsync", "install",
        "chown", "picotool", "udevadm", "systemctl", "stat", "runuser", "dpkg-query", "dpkg", "timeout",
    ):
        command = binary / name
        command.write_text(FAKE_TOOL, encoding="utf-8", newline="\n")
        command.chmod(0o755)
    temporary = tmp_path / "temporary"
    temporary.mkdir()
    event_log = tmp_path / "events.log"
    environment = {
        **os.environ,
        "PATH": str(binary) + os.pathsep + os.environ.get("PATH", ""),
        "APPLIANCE_TEST_ROOT": shell_path(tmp_path),
        "EVENT_LOG": shell_path(event_log),
        "TMPDIR": shell_path(temporary),
    }

    class Appliance:
        stage = checkout / "editor/dist-stage"
        installed_stage = system / "opt/bosun-hub/stage"

        def build_stage(self, entry="stage-kiosk.html"):
            self.stage.mkdir(parents=True, exist_ok=True)
            (self.stage / entry).write_text("<p>new Stage</p>\n")

        def run(self, **overrides):
            result = subprocess.run(
                [bash, "--noprofile", "--norc", shell_path(source / "install.sh")],
                env={**environment, **overrides}, text=True, capture_output=True, timeout=INSTALLER_TIMEOUT,
            )
            events = event_log.read_text().splitlines() if event_log.exists() else []
            assert not any(line.startswith("picotool ") or line == "picotool" for line in events)
            return result, events

    instance = Appliance()
    instance.system = system
    instance.source = source
    return instance


@pytest.mark.parametrize("missing", ["stage", "kiosk/bosun-hdmi-recovery.py", "kiosk/bosun-stage-watchdog.py",
                                     "udev/60-bosun-update.rules",
                                     "pi-update/install_package.py", "systemd/bosun-pi-update.path",
                                     "wifi/bosun_wifi.py", "systemd/bosun-wifi.path", "systemd/bosun-wifi.service",
                                     "hotspot/80-bosun-hotspot.conf", "hotspot/hostapd.conf.example"])
def test_missing_build_or_checkout_fails_before_any_appliance_mutation(appliance, missing):
    if missing != "stage":
        appliance.build_stage()
        (appliance.source / missing).unlink()
    result, events = appliance.run()
    assert result.returncode != 0
    assert events == []


@pytest.mark.parametrize("entry", ["stage-kiosk.html", "index.html"])
def test_fresh_install_sets_access_and_native_support_before_starting_services(appliance, entry):
    appliance.build_stage(entry)
    result, events = appliance.run(EXISTING_USER="0")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (appliance.installed_stage / "index.html").read_text() == "<p>new Stage</p>\n"
    assert (appliance.system / "etc/udev/rules.d/60-bosun-update.rules").is_file()
    assert (appliance.system / "etc/systemd/system/bosun-hub.service.d/update-timeout.conf").read_text() == (
        "[Service]\nTimeoutStopSec=3600\n")
    assert (appliance.system / "etc/udev/rules.d/99-bosun-kiosk-input.rules").is_file()
    first_restart = next(i for i, line in enumerate(events) if line.startswith("systemctl restart "))
    before_start = events[:first_restart]
    assert before_start.index("udevadm control --reload") < before_start.index(
        "udevadm trigger --action=change --subsystem-match=input"
    ) < before_start.index("udevadm settle --timeout=10")
    assert any(line.startswith("apt-get install ") and "picotool" in line and "seatd" in line
               for line in before_start)
    for group in ("audio", "video", "input", "render", "plugdev", "dialout", "bluetooth"):
        assert f"usermod --append --groups {group} bosun" in before_start
    assert "systemctl enable --now seatd.service" in before_start
    assert any(line.startswith("systemctl enable ") and "bosun-wayvnc.service" in line for line in events)


def test_install_enables_the_stage_watchdog_after_the_kiosk(appliance):
    appliance.build_stage()
    result, events = appliance.run()
    assert result.returncode == 0, result.stdout + result.stderr
    name = "bosun-stage-watchdog.service"
    assert (appliance.system / "etc/systemd/system" / name).read_bytes() == (
        SOURCE / "systemd" / name).read_bytes()
    assert (appliance.system / "opt/bosun-hub/kiosk/bosun-stage-watchdog.py").is_file()
    assert f"systemctl enable {name}" in events
    assert events.index("systemctl restart bosun-kiosk.service") < events.index(f"systemctl restart {name}")


def test_existing_stage_is_preserved_without_replacement_build(appliance):
    appliance.installed_stage.mkdir(parents=True)
    (appliance.installed_stage / "index.html").write_text("existing Stage\n")
    (appliance.installed_stage / "retained.js").write_text("existing bundle\n")
    result, _ = appliance.run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert (appliance.installed_stage / "index.html").read_text() == "existing Stage\n"
    assert (appliance.installed_stage / "retained.js").read_text() == "existing bundle\n"


@pytest.mark.parametrize("failed_service", ["bosun-hub.service", "bosun-kiosk.service"])
def test_inactive_service_is_reported_as_failed_install(appliance, failed_service):
    appliance.build_stage()
    result, _ = appliance.run(FAIL_SERVICE=failed_service)
    assert result.returncode != 0


def test_install_hands_only_stage_to_the_hub_account(appliance):
    appliance.build_stage()
    # Left by an earlier installer that ran chown -R bosun:bosun /opt/bosun-hub.
    (appliance.system / "opt/bosun-hub/boot-splash").mkdir(parents=True)
    result, events = appliance.run()
    assert result.returncode == 0, result.stdout + result.stderr
    dest = shell_path(appliance.system) + "/opt/bosun-hub"
    first_restart = next(i for i, line in enumerate(events) if line.startswith("systemctl restart "))
    chowns = [line for line in events[:first_restart] if line.startswith("chown ")]
    assert f"chown root:root {dest}" in chowns
    assert [line for line in events if line.startswith("chown -R bosun:bosun")] == [
        f"chown -R bosun:bosun {dest}/stage"]
    root_owned = " ".join(line for line in chowns if line.startswith("chown -R root:root ")).split()
    for name in ("bosun_hub", "kiosk", "README.md", "requirements.txt", "boot-splash"):
        assert f"{dest}/{name}" in root_owned
    assert f"{dest}/stage" not in root_owned
    unit = (appliance.system / "etc/systemd/system/bosun-hub.service").read_text()
    assert "StateDirectory=bosun-hub/boot-logo" in unit
    assert "--boot-logo-dir /var/lib/bosun-hub/boot-logo" in unit


def test_present_packages_need_no_network(appliance):
    appliance.build_stage()
    result, events = appliance.run(PACKAGES_PRESENT="1")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "skipping apt-get" in result.stdout
    assert not any(line.startswith("apt-get") for line in events)
    assert any(line.startswith("dpkg-query -W ") and line.endswith(" openssh-client") for line in events)


def test_a_missing_package_installs_the_full_list(appliance):
    appliance.build_stage()
    result, events = appliance.run(PACKAGES_PRESENT="1", MISSING_PACKAGE="openssh-client")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "installing: openssh-client" in result.stdout
    apt = [line for line in events if line.startswith("apt-get")]
    assert apt[0] == "apt-get update -qq"
    assert apt[1].startswith("apt-get install -y -qq ") and "picotool" in apt[1] and "openssh-client" in apt[1]


def test_missing_bluetooth_packages_are_added_without_a_time_limit_on_dpkg(appliance):
    appliance.build_stage()
    result, events = appliance.run(PACKAGES_PRESENT="1", MISSING_PACKAGE="python3-dbus-fast")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "installing for Bluetooth editing: python3-dbus-fast" in result.stdout
    options = "-y -qq --no-install-recommends"
    assert [line for line in events if line.startswith(("apt-get", "timeout"))] == [
        "timeout 120 apt-get update -qq",
        "apt-get update -qq",
        f"timeout 600 apt-get install {options} --download-only python3-dbus-fast",
        f"apt-get install {options} --download-only python3-dbus-fast",
        f"apt-get install {options} --no-download python3-dbus-fast",
    ]
    assert "Bluetooth packages were not installed" not in result.stderr


def test_bluetooth_packages_share_the_main_package_list_refresh(appliance):
    appliance.build_stage()
    result, events = appliance.run()
    assert result.returncode == 0, result.stdout + result.stderr
    apt = [line for line in events if line.startswith(("apt-get", "timeout"))]
    assert apt.count("apt-get update -qq") == 1
    assert not any(line.startswith("timeout 120 apt-get update") for line in apt)
    assert any("--no-download bluez python3-dbus-fast" in line for line in apt)
    assert any("--no-download hostapd dnsmasq-base" in line for line in apt)


def test_missing_hotspot_packages_are_added_after_one_list_refresh(appliance):
    appliance.build_stage()
    result, events = appliance.run(PACKAGES_PRESENT="1", MISSING_PACKAGE="dnsmasq-base")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "installing for the Wi-Fi hotspot: dnsmasq-base" in result.stdout
    options = "-y -qq --no-install-recommends"
    assert [line for line in events if line.startswith(("apt-get", "timeout"))] == [
        "timeout 120 apt-get update -qq",
        "apt-get update -qq",
        f"timeout 600 apt-get install {options} --download-only dnsmasq-base",
        f"apt-get install {options} --download-only dnsmasq-base",
        f"apt-get install {options} --no-download dnsmasq-base",
    ]
    assert "warning" not in result.stderr


@pytest.mark.parametrize("failure", [{"OFFLINE": "1"}, {"BROKEN_DPKG": "1"}])
def test_hotspot_packages_never_fail_the_installation(appliance, failure):
    appliance.build_stage()
    result, events = appliance.run(PACKAGES_PRESENT="1", MISSING_PACKAGE="hostapd", **failure)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "warning: hostapd and dnsmasq-base were not installed" in result.stderr
    assert "Bluetooth packages were not installed" not in result.stderr
    assert "systemctl restart bosun-hub.service" in events


@pytest.mark.parametrize("failure", [{"OFFLINE": "1"}, {"BROKEN_DPKG": "1"}])
def test_bluetooth_packages_never_fail_the_installation(appliance, failure):
    appliance.build_stage()
    result, events = appliance.run(PACKAGES_PRESENT="1", MISSING_PACKAGE="bluez", **failure)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "warning: Bluetooth packages were not installed" in result.stderr
    assert "systemctl restart bosun-hub.service" in events
    if "OFFLINE" in failure:
        assert not any("--no-download" in line for line in events)


def rfkill(appliance, name, kind, soft):
    device = appliance.system / "sys/class/rfkill" / name
    device.mkdir(parents=True)
    (device / "type").write_text(kind + "\n", newline="\n")
    (device / "soft").write_text(f"{soft}\n", newline="\n")
    return device / "soft"


def test_install_unblocks_a_soft_blocked_bluetooth_adapter_and_nothing_else(appliance):
    # Raspberry Pi OS: setting the Wi-Fi country unblocked only Wi-Fi.
    appliance.build_stage()
    bluetooth = rfkill(appliance, "rfkill0", "bluetooth", 1)
    wifi = rfkill(appliance, "rfkill1", "wlan", 1)
    result, _ = appliance.run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert bluetooth.read_text().strip() == "0"
    assert wifi.read_text().strip() == "1"
    assert "unblocked Bluetooth (rfkill0)" in result.stdout
    assert result.stdout.index("unblocked Bluetooth") < result.stdout.index("== status ==")


def test_an_unblocked_bluetooth_adapter_is_left_alone(appliance):
    appliance.build_stage()
    bluetooth = rfkill(appliance, "rfkill0", "bluetooth", 0)
    result, _ = appliance.run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert bluetooth.read_text().strip() == "0"
    assert "Bluetooth (rfkill" not in result.stdout + result.stderr


OLD_CHROMIUM, GOOD_CHROMIUM = "1:156.0.8078.73", "1:156.0.8078.108"


def cpu(appliance, part):
    (appliance.system / "proc").mkdir(exist_ok=True)
    (appliance.system / "proc/cpuinfo").write_text(
        f"processor\t: 0\nCPU implementer\t: 0x41\nCPU part\t: {part}\n", newline="\n")


def test_a_chromium_that_crashes_on_a_cortex_a53_is_updated_before_any_service(appliance):
    appliance.build_stage()
    cpu(appliance, "0xd03")
    result, events = appliance.run(PACKAGES_PRESENT="1", CHROMIUM_VERSION=OLD_CHROMIUM,
                                   CHROMIUM_CANDIDATE=GOOD_CHROMIUM)
    assert result.returncode == 0, result.stdout + result.stderr
    packages = "chromium chromium-common chromium-l10n chromium-sandbox"
    assert [line for line in events if line.startswith(("apt-get", "timeout"))] == [
        "timeout 120 apt-get update -qq",
        "apt-get update -qq",
        f"timeout 900 apt-get install -y -qq --only-upgrade --download-only {packages}",
        f"apt-get install -y -qq --only-upgrade --download-only {packages}",
        # dpkg is never under a time limit.
        f"apt-get install -y -qq --only-upgrade --no-download {packages}",
    ]
    # The hub keeps answering Desktop meanwhile.
    assert events.index(f"apt-get install -y -qq --only-upgrade --no-download {packages}") < next(
        i for i, line in enumerate(events) if line.startswith("systemctl restart "))
    assert "was not updated" not in result.stderr


@pytest.mark.parametrize("failure", [{"OFFLINE": "1"}, {"BROKEN_DPKG": "1"}, {"CHROMIUM_CANDIDATE": OLD_CHROMIUM}])
def test_a_chromium_that_cannot_be_updated_never_fails_the_installation(appliance, failure):
    appliance.build_stage()
    cpu(appliance, "0xd03")
    result, events = appliance.run(PACKAGES_PRESENT="1", CHROMIUM_VERSION=OLD_CHROMIUM, **failure)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "warning: Chromium was not updated" in result.stderr
    assert "systemctl restart bosun-kiosk.service" in events
    if "OFFLINE" in failure:
        assert not any("--no-download" in line for line in events)


@pytest.mark.parametrize("part, version", [
    ("0xd03", GOOD_CHROMIUM),          # already fixed
    ("0xd03", "1:157.0.8100.20"),      # newer: the installer does not chase releases
    ("0xd08", OLD_CHROMIUM),           # Pi 4
    ("0xd0b", OLD_CHROMIUM),           # Pi 5
    ("0xd03", ""),                     # no Chromium package to read
])
def test_other_pis_and_fixed_chromium_need_no_network(appliance, part, version):
    appliance.build_stage()
    cpu(appliance, part)
    result, events = appliance.run(PACKAGES_PRESENT="1", CHROMIUM_VERSION=version)
    assert result.returncode == 0, result.stdout + result.stderr
    if version:
        assert not any(line.startswith("apt-get") for line in events)
        assert "Chromium update" not in result.stdout


def test_install_sets_up_the_signed_pi_self_update(appliance):
    appliance.build_stage()
    result, events = appliance.run()
    assert result.returncode == 0, result.stdout + result.stderr
    system, root = appliance.system, shell_path(appliance.system)
    assert (system / "etc/bosun/allowed_signers").read_bytes() == (appliance.source / "allowed_signers").read_bytes()
    assert (system / "usr/local/libexec/bosun-pi-update").read_bytes() == (
        SOURCE / "pi-update/install_package.py").read_bytes()
    for name in ("bosun-pi-update.path", "bosun-pi-update.service"):
        assert (system / "etc/systemd/system" / name).read_bytes() == (SOURCE / "systemd" / name).read_bytes()
    assert any(line.startswith("install -o root -g root -m 0644 ") and
               line.endswith(f"{root}/etc/bosun/allowed_signers") for line in events)
    assert any(line.startswith("install -o root -g root -m 0755 ") and
               line.endswith(f"{root}/usr/local/libexec/bosun-pi-update") for line in events)
    assert events.index("systemctl daemon-reload") < events.index("systemctl enable --now bosun-pi-update.path")
    # The installer may run inside bosun-pi-update.service: only enable that unit.
    assert [line for line in events if "bosun-pi-update.service" in line and line.startswith("systemctl")] == [
        "systemctl enable bosun-pi-update.service"]
    unit = (system / "etc/systemd/system/bosun-hub.service").read_text()
    assert "StateDirectory=bosun-hub/pi-update" in unit


def test_install_sets_up_the_wifi_helper_and_leaves_the_hotspot_alone(appliance):
    appliance.build_stage()
    system, root = appliance.system, shell_path(appliance.system)
    # A hotspot set up by hand (hotspot/README.md) before this release.
    units = system / "etc/systemd/system"
    manual = {units / "bosun-hotspot.service": b"[Service]\nExecStart=/usr/sbin/hostapd /etc/hostapd/bosun.conf\n",
              units / "multi-user.target.wants/bosun-hotspot.service": b"enabled\n",
              system / "etc/hostapd/bosun.conf": b"ssid=Mine\nwpa_passphrase=kept-secret\n",
              system / "etc/NetworkManager/conf.d/80-bosun-hotspot.conf": b"[device-bosun-hotspot]\n"}
    for path, content in manual.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
    result, events = appliance.run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert (system / "usr/local/libexec/bosun-wifi").read_bytes() == (SOURCE / "wifi/bosun_wifi.py").read_bytes()
    assert any(line.startswith("install -o root -g root -m 0755 ") and
               line.endswith(f"{root}/usr/local/libexec/bosun-wifi") for line in events)
    for name in ("bosun-wifi.path", "bosun-wifi.service"):
        assert (units / name).read_bytes() == (SOURCE / "systemd" / name).read_bytes()
    library = system / "usr/local/share/bosun-wifi"
    for name, source in (("bosun-hotspot.service", "systemd/bosun-hotspot.service"),
                         ("80-bosun-hotspot.conf", "hotspot/80-bosun-hotspot.conf"),
                         ("hostapd.conf.example", "hotspot/hostapd.conf.example")):
        assert (library / name).read_bytes() == (SOURCE / source).read_bytes()
    assert f"install -d -o root -g root -m 0755 {root}/usr/local/share/bosun-wifi" in events
    assert events.index("systemctl daemon-reload") < events.index("systemctl enable --now bosun-wifi.path")
    # The helper runs only when the hub asks; the hotspot is never started or stopped here.
    assert not any(line.startswith("systemctl") and ("bosun-hotspot" in line or "bosun-wifi.service" in line)
                   for line in events)
    for path, content in manual.items():
        assert path.read_bytes() == content, path
    unit = (units / "bosun-hub.service").read_text()
    assert "StateDirectory=bosun-hub/wifi" in unit


def test_no_installer_script_changes_the_hotspot():
    for name in ("install.sh", "quick-install.sh", "install-native-updater.sh", "install-boot-splash.sh"):
        script = (SOURCE / name).read_text(encoding="utf-8")
        assert "/etc/hostapd" not in script and "NetworkManager/conf.d" not in script, name
        assert not [line for line in script.splitlines()
                    if re.search(r"\b(systemctl|nmcli)\b", line) and "hotspot" in line], name


def test_checkout_without_a_release_key_installs_without_self_update(appliance):
    appliance.build_stage()
    (appliance.source / "allowed_signers").unlink()
    result, _ = appliance.run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert "Desktop cannot update this Pi" in result.stderr
    assert not (appliance.system / "etc/bosun/allowed_signers").exists()


def test_no_installer_script_stops_or_restarts_the_running_self_update():
    for name in ("install.sh", "quick-install.sh", "install-native-updater.sh", "install-boot-splash.sh"):
        lines = [line.strip() for line in (SOURCE / name).read_text(encoding="utf-8").splitlines()
                 if re.search(r"\bsystemctl\b", line) and "bosun-pi-update" in line
                 and not line.strip().startswith("#")]
        assert lines in ([], ["systemctl enable bosun-pi-update.service",
                              "systemctl enable --now bosun-pi-update.path"]), name


@pytest.fixture
def splash_installer(appliance, tmp_path):
    """install-boot-splash.sh on an installed appliance, with fake OS tools."""
    system, source = appliance.system, appliance.source
    script = (SOURCE / "install-boot-splash.sh").read_text(encoding="utf-8").replace("$EUID", "0")
    script = script.replace(
        "set -euo pipefail\n",
        f'set -euo pipefail\nexport PATH="{shell_path(tmp_path / "fake-bin")}:$PATH"\n', 1)
    for prefix in ("/opt/bosun-hub", "/etc/systemd/system", "/usr/local/libexec", "/proc/device-tree/model"):
        script = script.replace(prefix, shell_path(system) + prefix)
    (source / "install-boot-splash.sh").write_text(script, encoding="utf-8", newline="\n")
    shutil.copytree(SOURCE / "boot-splash", source / "boot-splash",
                    ignore=shutil.ignore_patterns("__pycache__"))
    (tmp_path / "fake-bin/python3").write_text(FAKE_TOOL, encoding="utf-8", newline="\n")
    (tmp_path / "fake-bin/python3").chmod(0o755)
    (system / "proc/device-tree").mkdir(parents=True)
    (system / "proc/device-tree/model").write_text("Raspberry Pi 3 Model B Rev 1.2")
    (system / "etc/systemd/system/bosun-kiosk.service").write_text("[Service]\n")
    (system / "opt/bosun-hub").mkdir(parents=True)
    git_bash = Path(r"C:\Program Files\Git\bin\bash.exe")
    bash = str(git_bash) if os.name == "nt" and git_bash.is_file() else shutil.which("bash")
    events_log = tmp_path / "events.log"

    def run(**overrides):
        environment = {
            **os.environ, "PATH": str(tmp_path / "fake-bin") + os.pathsep + os.environ.get("PATH", ""),
            "APPLIANCE_TEST_ROOT": shell_path(tmp_path), "EVENT_LOG": shell_path(events_log),
            "TMPDIR": shell_path(tmp_path / "temporary"), **overrides,
        }
        result = subprocess.run([bash, "--noprofile", "--norc", shell_path(source / "install-boot-splash.sh")],
                                env=environment, text=True, capture_output=True, timeout=INSTALLER_TIMEOUT)
        return result, events_log.read_text().splitlines() if events_log.exists() else []

    return SimpleNamespace(system=system, run=run)


def test_splash_installer_reapplies_the_logo_after_refreshing_pictures(splash_installer):
    system = splash_installer.system
    units = system / "etc/systemd/system"
    for name in ("bosun-framebuffer-splash.service", "bosun-framebuffer-splash-80.service"):
        (units / name).write_text("[Service]\n")
    (system / "opt/bosun-hub/boot-splash").mkdir()
    result, events = splash_installer.run()
    assert result.returncode == 0, result.stdout + result.stderr
    assert (system / "usr/local/libexec/bosun-boot-logo").read_bytes() == (
        SOURCE / "boot-splash/apply_logo.py").read_bytes()
    for name in ("bosun-boot-logo.service", "bosun-boot-logo.path"):
        assert (units / name).read_bytes() == (SOURCE / "systemd" / name).read_bytes()
    root = shell_path(system)
    assert any(line.startswith("install -o root -g root -m 0755 ") and
               line.endswith(f"{root}/usr/local/libexec/bosun-boot-logo") for line in events)
    assert f"chown root:root {root}/opt/bosun-hub" in events
    assert f"chown -R root:root {root}/opt/bosun-hub/boot-splash" in events
    reload, stop, enable, restart = (events.index(line) for line in (
        "systemctl daemon-reload",
        "systemctl stop bosun-boot-logo.path bosun-boot-logo.service",
        "systemctl enable --now bosun-boot-logo.path",
        "systemctl restart bosun-boot-logo.service",
    ))
    render = next(i for i, line in enumerate(events) if "render.py" in line)
    # No applier run can overwrite a picture while the refresh replaces it,
    # and the refreshed pictures get the custom logo again afterwards.
    assert reload < stop < render < enable < restart
    for picture in ("splash", "splash-45", "splash-65", "splash-80"):
        assert (system / f"opt/bosun-hub/boot-splash/{picture}.bin").read_text() == f"new {picture}\n"
    assert not list((system / "opt/bosun-hub/boot-splash").glob(".pictures.*"))


def test_splash_installer_sets_up_the_applier_without_framebuffer_pictures(splash_installer):
    result, events = splash_installer.run(FAIL_RESTART="bosun-boot-logo.service")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "custom startup logo was not applied" in result.stderr
    assert "display stays black until Chromium starts" in result.stdout
    assert not any("render.py" in line or line.startswith("systemctl stop ") for line in events)
    assert "systemctl enable --now bosun-boot-logo.path" in events
    assert "systemctl restart bosun-boot-logo.service" in events
