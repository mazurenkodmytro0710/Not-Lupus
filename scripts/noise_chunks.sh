#!/usr/bin/env bash
# Run eval/noise.py in bounded chunks with a free-RAM guard (Windows). Usage: scripts/noise_chunks.sh <split> <chunk> <rounds>
split=${1:-holdout}; chunk=${2:-150}; rounds=${3:-1}
for i in $(seq 1 "$rounds"); do
  free=$(powershell -NoProfile -Command "[math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory/1MB,2)" | tr ',' '.')
  echo "round $i: free RAM ${free} GB"
  awk "BEGIN{exit !($free < 0.8)}" && { echo "free RAM below 0.8 GB, stopping"; exit 2; }
  .venv/Scripts/python.exe -W ignore eval/noise.py --split "$split" --workers 1 --max-tasks "$chunk" | grep -E "tasks to run|Wrote" || exit 1
done
