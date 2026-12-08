#!/usr/bin/env python3
"""Turn greilick/client.json and greilick/custom.json into the environment variables
greilick-windows.yml's build steps read.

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
sed and shell steps, or custom.json disagrees with client.json.

Usage:
    python load_config.py [--client PATH] [--custom PATH] [--github-env PATH]

With --github-env the variables are appended to that file (pass "$GITHUB_ENV");
without it they are printed, one NAME=value per line.
"""

import argparse
import base64
import json
import re
import sys

# The keys a secrets.json carries that the Windows workflow still reads. Anything in
# client.json outside this set is an error, so a typo cannot quietly drop a setting.
STRING_KEYS = (
    "server", "serverPort", "key", "apiServer", "appname", "filename", "compname",
    "urlLink", "downloadLink", "update_public_key",
    "themeColor", "themeSurfaceLight", "themeSurfaceDark", "themeMeColor",
)
BOOL_KEYS = ("rdgen", "delayFix", "xOffline", "removeNewVersionNotif")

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
            "(id_ed25519.pub on remote.rapidchangeatc.com) in greilick/client.json."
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
    if custom.get("conn-type") == "incoming":
        rendezvous = custom.get("override-settings", {}).get("custom-rendezvous-server")
        if rendezvous != v["server"]:
            raise ConfigError(
                f"custom.json override-settings.custom-rendezvous-server is "
                f"{rendezvous!r}; client.json server is {v['server']!r}"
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--client", default="greilick/client.json")
    parser.add_argument("--custom", default="greilick/custom.json")
    parser.add_argument("--github-env", help="append NAME=value lines to this file")
    args = parser.parse_args(argv)

    try:
        env = build_env(_load(args.client), _load(args.custom))
    except ConfigError as e:
        print(f"::error::{e}", file=sys.stderr)
        return 1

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
