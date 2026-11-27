#!/usr/bin/env bash
cd "$(dirname "$0")"
python3 send_wake.py --wait-for-pc
