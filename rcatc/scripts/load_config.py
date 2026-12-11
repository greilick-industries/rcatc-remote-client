#!/usr/bin/env python3
"""Turn one app's rcatc/<app>/client.json and rcatc/<app>/custom.json into the
environment variables rcatc-windows.yml's build steps read. --app picks the folder
(remote-support or support-console, KICKOFF RRC-WIN7); --client and --custom
override either path.

Upstream RDGen builds these values in rdgenerator/views.py, generate_custom_client(),
writes them to an encrypted secrets.json, and the generator workflow's decrypt-secrets
action loads them into GITHUB_ENV. We commit the settings instead (KICKOFF RRC-WIN1,
ruling 3), and this script stands in for both halves:

  * it applies the same defaults and clean-ups generate_custom_client() applies to the
    form values (an empty port becomes 21116, an empty apiServer becomes server:21114,
    an empty urlLink / downloadLink becomes the stock rustdesk.com link, which the
    workflow's "change url" / "change download link" steps then leave alone, the
    appname loses its spaces, the company name has '&' escaped for sed, and so on);
  * it encodes custom.json into the `custom` value exactly as generate_custom_client()
    does: base64 of json.dumps(...) as ASCII.

It fails, rather than building a client that would silently talk to the wrong server,
when the server key is empty, a value cannot be passed safely through the workflow's
sed and shell steps, or custom.json disagrees with client.json. An incoming
custom.json must override custom-rendezvous-server to client.json's server; an
outgoing one must override both custom-rendezvous-server and key to client.json's
server and key; any other conn-type fails.

It also writes and checks the client's settings file, custom_.txt (KICKOFF RRC-WIN4).
The package job used to write it with `echo -n "$CUSTOM"` from a step env alias of
`custom`; on the Windows runner environment names are case-insensitive, the alias
merged into the existing `custom`, Git Bash saw no `$CUSTOM`, and run 48541303339
shipped a 0-byte file. So the file is written here, from the same value, and checked:

  --write-custom PATH  writes the base64 `custom` value to PATH: ASCII, no newline,
                       no BOM.
  --check-custom PATH  fails unless PATH is non-empty, is strict base64, decodes to
                       JSON, and that JSON equals custom.json parsed. It first runs a
                       self-test on every call: a correct file must pass, and an empty
                       file and a one-character change must both fail.

Usage:
    python load_config.py --app {remote-support,support-console}
                          [--client PATH] [--custom PATH] [--github-env PATH]
                          [--write-custom PATH] [--check-custom PATH]

With --github-env the variables are appended to that file (pass "$GITHUB_ENV");
without it, and without --write-custom or --check-custom, they are printed, one
NAME=value per line.
"""

import argparse
import base64
import binascii
import json
import os
import re
import sys
import tempfile

# RustDesk's check on the app name (src/platform/windows.rs): letters, digits, hyphen, underscore.
APP_NAME_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_-]*")

# The keys a secrets.json carries that the Windows workflow still reads. Anything in
# client.json outside this set is an error, so a typo cannot quietly drop a setting.
STRING_KEYS = (
    "server", "serverPort", "key", "apiServer", "appname", "filename", "compname",
    "urlLink", "downloadLink", "update_public_key",
    "themeColor", "themeSurfaceLight", "themeSurfaceDark", "themeMeColor",
)
BOOL_KEYS = ("rdgen", "delayFix", "xOffline", "removeNewVersionNotif")

# The apps this repo builds (KICKOFF RRC-WIN7, ruling 1): each has its own settings
# folder, rcatc/<app>/, holding client.json and custom.json. The workflow's `app`
# input takes the same values.
APPS = ("remote-support", "support-console")
RCATC_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Characters that would break the workflow's `sed -e 's|old|new|'` steps, its quoted
# shell arguments or a GITHUB_ENV line.
UNSAFE = re.compile(r'[|"\'`$\\\r\n]')
HEX6 = re.compile(r"#?[0-9A-Fa-f]{6}")


class ConfigError(Exception):
    pass


def _load(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        raise ConfigError(f"{path} not found")
    except json.JSONDecodeError as e:
        raise ConfigError(f"{path} is not valid JSON: {e}")


def build_env(client, custom):
    """Return the ordered NAME -> value map for GITHUB_ENV."""
    if not isinstance(client, dict):
        raise ConfigError("client.json must be a JSON object")
    if not isinstance(custom, dict):
        raise ConfigError("custom.json must be a JSON object")

    unknown = sorted(set(client) - set(STRING_KEYS) - set(BOOL_KEYS))
    if unknown:
        raise ConfigError(f"client.json has unknown key(s): {', '.join(unknown)}")
    missing = [k for k in STRING_KEYS + BOOL_KEYS if k not in client]
    if missing:
        raise ConfigError(f"client.json is missing key(s): {', '.join(missing)}")
    for k in STRING_KEYS:
        if not isinstance(client[k], str):
            raise ConfigError(f"client.json: {k} must be a string")
    for k in BOOL_KEYS:
        if not isinstance(client[k], bool):
            raise ConfigError(f"client.json: {k} must be true or false")

    v = {k: client[k].strip() for k in STRING_KEYS}

    # Ruling 5: no build without the server's public key.
    if not v["key"]:
        raise ConfigError(
            "client.json: key is empty. Put the RustDesk server's public key "
            "(id_ed25519.pub on remote.rapidchangeatc.com) in rcatc/client.json."
        )
    if not v["server"]:
        raise ConfigError("client.json: server is empty")

    # generate_custom_client() defaults, in its order.
    if not v["serverPort"]:
        v["serverPort"] = "21116"
    if not v["serverPort"].isdigit():
        raise ConfigError(f"client.json: serverPort must be a number, got {v['serverPort']!r}")
    if not v["apiServer"]:
        v["apiServer"] = v["server"] + ":21114"
    if not v["urlLink"]:
        v["urlLink"] = "https://rustdesk.com"
    if not v["downloadLink"]:
        v["downloadLink"] = "https://rustdesk.com/download"

    remove_notif = client["removeNewVersionNotif"]
    if v["update_public_key"]:
        # generate_custom_client(): a custom update key forces the notice back on.
        remove_notif = False

    appname_display = v["appname"] or "rustdesk"
    appname = re.sub(r"[:|\\/]", "", appname_display).replace(" ", "")
    if not appname.isascii():
        appname = "rustdesk"
    if appname.lower() == "rustdesk":
        appname = "rustdesk"

    filename = v["filename"] or "rustdesk"
    if filename.isascii():
        filename = re.sub(r"[^\w\s-]", "_", filename).strip().replace(" ", "_")
    else:
        filename = "rustdesk"

    compname = v["compname"] or "Purslane Ltd"

    for name, value in (("appname", appname_display), ("compname", compname),
                        ("server", v["server"]), ("key", v["key"]),
                        ("apiServer", v["apiServer"]), ("urlLink", v["urlLink"]),
                        ("downloadLink", v["downloadLink"]),
                        ("update_public_key", v["update_public_key"])):
        if UNSAFE.search(value):
            raise ConfigError(
                f"client.json: {name} contains a character the workflow cannot pass "
                f"through sed or the shell safely (| \" ' ` $ \\ or a line break)"
            )
    compname = compname.replace("&", "\\&")

    themes = {}
    for k in ("themeColor", "themeSurfaceLight", "themeSurfaceDark", "themeMeColor"):
        c = v[k]
        if c and not HEX6.fullmatch(c):
            raise ConfigError(f"client.json: {k} must be RRGGBB or #RRGGBB, got {c!r}")
        themes[k] = ("#" + c.lstrip("#").upper()) if c else ""

    # custom.json must agree with client.json where generate_custom_client() writes the
    # same value into both.
    if appname.lower() != "rustdesk" and custom.get("app-name") != appname_display:
        raise ConfigError(
            f"custom.json app-name is {custom.get('app-name')!r}; client.json appname "
            f"is {appname_display!r}"
        )
    # KICKOFF RRC-WIN8, ruling 1: app-name must equal the file name and be a name RustDesk's
    # own install check accepts (its `reg add` / `sc create` calls take the name unquoted, so
    # a space fails the in-app Install). Checked on the raw custom.json value.
    cname = custom.get("app-name")
    if not isinstance(cname, str) or cname != filename:
        raise ConfigError(
            f"custom.json app-name is {cname!r}; it must equal client.json filename {filename!r}"
        )
    if not APP_NAME_RE.fullmatch(cname):
        raise ConfigError(
            f"custom.json app-name {cname!r} is not a name RustDesk's Install accepts: it must "
            f"start with a letter, digit, underscore or hyphen and hold only letters, digits, "
            f"hyphens and underscores (no spaces)"
        )
    # KICKOFF RRC-WIN7, ruling 5: each direction must name our server, and any other
    # conn-type (or none, which RustDesk treats as both directions) fails.
    conn_type = custom.get("conn-type")
    overrides = custom.get("override-settings", {})
    if not isinstance(overrides, dict):
        raise ConfigError("custom.json override-settings must be a JSON object")
    rendezvous = overrides.get("custom-rendezvous-server")
    if conn_type == "incoming":
        if rendezvous != v["server"]:
            raise ConfigError(
                f"custom.json override-settings.custom-rendezvous-server is "
                f"{rendezvous!r}; client.json server is {v['server']!r}"
            )
    elif conn_type == "outgoing":
        if rendezvous != v["server"]:
            raise ConfigError(
                f"custom.json (outgoing) must set override-settings.custom-rendezvous-server "
                f"to client.json server {v['server']!r}; it is {rendezvous!r}"
            )
        if overrides.get("key") != v["key"]:
            raise ConfigError(
                f"custom.json (outgoing) must set override-settings.key to client.json "
                f"key {v['key']!r}; it is {overrides.get('key')!r}"
            )
    else:
        raise ConfigError(
            f"custom.json conn-type must be 'incoming' or 'outgoing', got {conn_type!r}"
        )
    if "password" in custom:
        raise ConfigError("custom.json must not carry a password (ruling 4)")

    encoded = base64.b64encode(json.dumps(custom).encode("ascii")).decode("ascii")

    def flag(b):
        return "true" if b else "false"

    return {
        "server": v["server"],
        "serverPort": v["serverPort"],
        "key": v["key"],
        "apiServer": v["apiServer"],
        "custom": encoded,
        # Read by the msi step only: an outgoing build passes --conn-type outgoing to
        # preprocess.py, so the msi neither creates the service nor sets the SAS policy.
        "connType": conn_type,
        "appname": appname,
        "filename": filename,
        "compname": compname,
        "urlLink": v["urlLink"],
        "downloadLink": v["downloadLink"],
        "rdgen": flag(client["rdgen"]),
        "delayFix": flag(client["delayFix"]),
        "xOffline": flag(client["xOffline"]),
        "removeNewVersionNotif": flag(remove_notif),
        "update_public_key": v["update_public_key"],
        **themes,
    }


def write_custom(path, encoded):
    """Write the `custom` value as custom_.txt: ASCII bytes, no newline, no BOM."""
    data = encoded.encode("ascii")
    if not data:
        raise ConfigError("the custom value is empty; refusing to write an empty custom_.txt")
    with open(path, "wb") as f:
        f.write(data)


def check_custom(path, custom):
    """Fail unless the file at path decodes to exactly the custom.json object."""
    try:
        with open(path, "rb") as f:
            data = f.read()
    except FileNotFoundError:
        raise ConfigError(f"{path} not found")
    if not data:
        raise ConfigError(f"{path} is empty")
    try:
        decoded = base64.b64decode(data, validate=True)
    except (binascii.Error, ValueError) as e:
        raise ConfigError(f"{path} is not strict base64 ({len(data)} bytes): {e}")
    try:
        parsed = json.loads(decoded.decode("ascii"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ConfigError(f"{path} does not decode to ASCII JSON: {e}")
    if parsed != custom:
        raise ConfigError(f"{path} decodes to JSON that differs from custom.json")


def self_test_check(encoded, custom):
    """The guard's probes, run before every real check: the correct file must pass, and
    an empty file and a one-character change must both fail."""
    mid = len(encoded) // 2
    swapped = "A" if encoded[mid] != "A" else "B"
    cases = (
        ("correct", encoded, True),
        ("empty", "", False),
        ("one character changed", encoded[:mid] + swapped + encoded[mid + 1:], False),
    )
    with tempfile.TemporaryDirectory() as d:
        probe = os.path.join(d, "custom_.txt")
        for name, content, should_pass in cases:
            with open(probe, "wb") as f:
                f.write(content.encode("ascii"))
            try:
                check_custom(probe, custom)
                passed = True
            except ConfigError:
                passed = False
            if passed != should_pass:
                raise ConfigError(
                    f"custom_.txt guard self-test: the {name} probe "
                    f"{'failed' if should_pass else 'passed'}; the guard is broken"
                )
    print("custom_.txt guard self-test: correct passes; empty and one-character change fail")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--app", choices=APPS, required=True,
                        help="which app's settings folder under rcatc/ to read")
    parser.add_argument("--client", help="override: path to client.json")
    parser.add_argument("--custom", help="override: path to custom.json")
    parser.add_argument("--github-env", help="append NAME=value lines to this file")
    parser.add_argument("--write-custom", metavar="PATH",
                        help="write the base64 custom value to PATH (ASCII, no newline, no BOM)")
    parser.add_argument("--check-custom", metavar="PATH",
                        help="fail unless PATH decodes to custom.json (runs the self-test first)")
    args = parser.parse_args(argv)
    app_dir = os.path.join(RCATC_DIR, args.app)
    args.client = args.client or os.path.join(app_dir, "client.json")
    args.custom = args.custom or os.path.join(app_dir, "custom.json")
    print(f"settings: {args.client}, {args.custom}", file=sys.stderr)

    try:
        custom = _load(args.custom)
        env = build_env(_load(args.client), custom)
        if args.write_custom:
            write_custom(args.write_custom, env["custom"])
            print(f"wrote {args.write_custom}: {os.path.getsize(args.write_custom)} bytes")
        if args.check_custom:
            self_test_check(env["custom"], custom)
            check_custom(args.check_custom, custom)
            print(f"{args.check_custom}: {os.path.getsize(args.check_custom)} bytes, "
                  f"decodes to custom.json")
    except ConfigError as e:
        print(f"::error::{e}", file=sys.stderr)
        return 1
    if (args.write_custom or args.check_custom) and not args.github_env:
        return 0

    lines = [f"{k}={val}\n" for k, val in env.items()]
    if args.github_env:
        with open(args.github_env, "a", encoding="utf-8") as f:
            f.writelines(lines)
        for k, val in env.items():
            shown = val if k != "custom" else f"<{len(val)} chars of base64>"
            print(f"{k}={shown}")
    else:
        sys.stdout.writelines(lines)
    return 0


if __name__ == "__main__":
    sys.exit(main())
