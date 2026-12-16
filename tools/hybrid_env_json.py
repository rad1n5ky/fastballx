"""Write the player's hybrid environment as JSON (for launchers that take an environment map, such as
the Nsight MCP server's gpu_trace.launch_session).

Usage: py -3 -I tools/hybrid_env_json.py <out.json> [VAR=value ...]

Same switches as tools/hybrid_smoke.sh: the base variables, then the "if not defined X set "X=V""
lines of run-hybrid/hybrid-env.cmd and kyty-preset.cmd in the launchers' order (the first value
wins); VAR=value arguments override everything (VAR= with no value removes VAR).
"""

import json
import os
import re
import sys

RUN = r"C:\fbx\run-hybrid"
LINE = re.compile(r'^if not defined ([A-Z0-9_]+) set "([A-Z0-9_]+)=([^"]*)"$')


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    env = {
        "APS5_GPU_ENGINE": "kyty",
        "APS5_GPU_ENGINE_TRACE": "1",
        "ANYPS5_LOG_FILE": "C:/fbx/run-hybrid/logs/anyps5.log",
        "KYTY_LABEL_MODE": "split",
        "KYTY_HANG_WATCHDOG": "0",
    }
    overrides = {}
    for arg in sys.argv[2:]:
        name, _, value = arg.partition("=")
        overrides[name] = value
    for name in ("hybrid-env.cmd", "kyty-preset.cmd"):
        with open(os.path.join(RUN, name), encoding="mbcs", errors="replace") as f:
            for line in f:
                m = LINE.match(line.strip())
                if m and m.group(1) not in env:
                    env[m.group(2)] = m.group(3)
    for name, value in overrides.items():
        if value == "":
            env.pop(name, None)
        else:
            env[name] = value
    with open(sys.argv[1], "w", encoding="utf-8") as f:
        json.dump(env, f, indent=0)
    print(f"{len(env)} variables -> {sys.argv[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
