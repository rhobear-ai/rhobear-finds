#!/bin/bash
# lanes_up.sh - start all board lanes with their own profiles/ports
cd "C:/Users/slang/OneDrive/Desktop/_Active/jobhunt"
PY=".venv-automatiq/Scripts/python.exe"
mkdir -p data/sessions/profiles/{gh1,hm1,as1,jb1,main}
LANE_PROFILE='C:\Users\slang\OneDrive\Desktop\_Active\jobhunt\data\sessions\profiles\gh1' LANE_PORT=8801 $PY -X utf8 tools/browser_lane.py serve &
LANE_PROFILE='C:\Users\slang\OneDrive\Desktop\_Active\jobhunt\data\sessions\profiles\hm1' LANE_PORT=8802 $PY -X utf8 tools/browser_lane.py serve &
LANE_PROFILE='C:\Users\slang\OneDrive\Desktop\_Active\jobhunt\data\sessions\profiles\as1' LANE_PORT=8803 $PY -X utf8 tools/browser_lane.py serve &
LANE_PROFILE='C:\Users\slang\OneDrive\Desktop\_Active\jobhunt\data\sessions\profiles\jb1' LANE_PORT=8804 $PY -X utf8 tools/browser_lane.py serve &
LANE_PROFILE='C:\Users\slang\AppData\Local\Temp\automatiq_chrome_fitualaa' LANE_PORT=8777 $PY -X utf8 tools/browser_lane.py serve &
wait
