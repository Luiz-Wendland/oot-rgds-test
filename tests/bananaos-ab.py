#!/usr/bin/env python3
import runpy
from pathlib import Path
p=runpy.run_path(str(Path(__file__).resolve().parents[1]/"tools/oot-bananaos-ab.py"))
line="[native-frame-window] target=60 host_fps=40.00 canonical=20 interpolated=20 dropped=0 max_ms=40.00\n"
log=("[rgds-native-fi] enabled=1 target=60; game clock unchanged\n"
     "[zc] original 20 Hz logic; GPU 320x240; FPS target 60\n"
     "[rgds-preflight] opt_profile=replay\n[native-dobra] requested=1; stacked panels only\n"
     "[rgds-scene] ns=1 scene=85 room=0 pause=0 game_frame=1 tasks=0\n"
     "opcoes: language=0 fixed_resolution=1 max_resolution=320 retro_filter=0\n"
     +line*35+"Fim do teste (45 s).\n")
r=p["summarize"](log,60)
assert r["windows"]==29 and r["mean"]==40 and r["canonical"]==580 and r["interpolated"]==580
for bad in (log.replace("scene=85","scene=82"),log.replace("target=60 host_fps","target=30 host_fps",1),
            log.replace("Fim do teste (45 s).",""), log.replace("max_resolution=320","max_resolution=640")):
    try:p["summarize"](bad,60)
    except ValueError:pass
    else:raise AssertionError("bad run accepted")
print("Firmware A/B log contract: steady-state windows and rejected scene/target/config/truncated runs")
