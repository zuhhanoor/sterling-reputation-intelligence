#!/bin/bash
cd "$(dirname "$0")"
echo "Starting Sterling... your browser will open in a few seconds."
(sleep 3; open http://127.0.0.1:8000/) &
python3 backend_server.py
