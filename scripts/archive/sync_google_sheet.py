#!/usr/bin/env python3
import os
from sync_master_tracker import sync_master_tracker

def sync_sheet():
    print("[SYNC] Invoking Master Tracker synchronization across all game tabs & Overview Dashboard...")
    sync_master_tracker()

if __name__ == "__main__":
    sync_sheet()
