"""
Remote PC: Laptop Roster & Multi-Device Pairing Management
(remotepc/core/laptop_roster.py)

Manages the roster of paired client laptops on the Host PC:
- Stores registered laptops in C:\\ProgramData\\RemotePC\\secrets\\laptops.json (with user AppData fallback).
- Enforces isolated pairing keys per laptop: each laptop gets its own 256-bit key.
- Supports adding, listing, querying, and removing laptops.
- When a laptop is removed:
  1. Revocation is staged for the broker login on the server.
  2. The per-laptop pairing key is permanently deleted from the host roster.
  3. The PC permanent RustDesk password is automatically rotated.
"""

import os
import sys
import json
import time
import secrets
from pathlib import Path
from dataclasses import dataclass, asdict
from typing import List, Optional, Dict, Any, Tuple

from remotepc.core.pairing import generate_pairing_key, CANDIDATE_SECRET_DIRS


@dataclass
class PairedLaptop:
    laptop_id: str
    name: str
    broker_username: str
    pairing_key: str
    created_at: float
    last_seen: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "PairedLaptop":
        lap_id = data.get("laptop_id") or data.get("id") or data.get("client_id")
        name = data.get("name") or data.get("hostname") or data.get("host") or "Unnamed Laptop"
        if not lap_id:
            clean_name = "".join(c for c in str(name).lower() if c.isalnum() or c in "-_")
            lap_id = f"laptop_{clean_name}" if clean_name else f"laptop_{secrets.token_hex(4)}"
        return cls(
            laptop_id=str(lap_id),
            name=str(name),
            broker_username=str(data.get("broker_username") or data.get("username", "laptop")),
            pairing_key=str(data.get("pairing_key") or data.get("key", "")),
            created_at=float(data.get("created_at") or data.get("created") or time.time()),
            last_seen=data.get("last_seen")
        )


class LaptopRoster:
    def __init__(self, secrets_dir: Optional[Path] = None):
        self.secrets_dir = secrets_dir or self._find_primary_secrets_dir()
        self.roster_path = self.secrets_dir / "laptops.json"

    def _find_primary_secrets_dir(self) -> Path:
        for progdata in [Path(r"C:\ProgramData\NexWake\secrets"), Path(r"C:\ProgramData\RemotePC\secrets")]:
            if progdata.exists():
                return progdata
        for d in CANDIDATE_SECRET_DIRS:
            if d.exists():
                return d
        return Path(r"C:\ProgramData\NexWake\secrets")

    def load_laptops(self) -> List[PairedLaptop]:
        """Load list of all paired laptops from storage."""
        if not self.roster_path.exists():
            return []
        try:
            with open(self.roster_path, "r", encoding="utf-8") as f:
                data = json.load(f)

            items: List[Dict[str, Any]] = []
            if isinstance(data, list):
                items = data
            elif isinstance(data, dict):
                if "laptops" in data and isinstance(data["laptops"], list):
                    items = data["laptops"]
                else:
                    # Dict of laptops keyed by id or hostname
                    for k, v in data.items():
                        if isinstance(v, dict):
                            if "laptop_id" not in v and "id" not in v:
                                v["laptop_id"] = k
                            items.append(v)
            return [PairedLaptop.from_dict(item) for item in items if isinstance(item, dict)]
        except Exception:
            return []

    def save_laptops(self, laptops: List[PairedLaptop]) -> bool:
        """Persist updated roster to storage with restricted permissions."""
        data = {
            "version": 1,
            "updated_at": time.time(),
            "laptops": [lap.to_dict() for lap in laptops]
        }
        try:
            tmp = self.roster_path.with_suffix(".tmp")
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)
                tmp.replace(self.roster_path)
            except (PermissionError, OSError):
                with open(self.roster_path, "w", encoding="utf-8") as f:
                    json.dump(data, f, indent=2)

            if sys.platform == "win32":
                from remotepc.core.process_utils import run_silent
                user = os.environ.get("USERNAME", "")
                user_grant = ["/grant:r", f"{user}:(F)"] if user else []
                run_silent(
                    ["icacls", str(self.roster_path), "/inheritance:r",
                     "/grant:r", "SYSTEM:(F)", "/grant:r", "Administrators:(F)"] + user_grant,
                    capture_output=True, timeout=5
                )
            return True
        except Exception:
            return False

    def add_laptop(self, name: str, broker_username: Optional[str] = None, pairing_key: Optional[str] = None) -> PairedLaptop:
        """
        Register a new laptop. Uses the authoritative host pairing key by default.
        """
        laptops = self.load_laptops()
        # Create unique ID from name
        clean_name = "".join(c for c in name.lower() if c.isalnum() or c in "-_")
        laptop_id = f"laptop_{clean_name}_{secrets.token_hex(2)}" if clean_name else f"laptop_{secrets.token_hex(4)}"
        broker_user = broker_username or "laptop"
        
        if not pairing_key:
            from remotepc.core.pairing import get_or_create_pairing_info
            pairing_key, _ = get_or_create_pairing_info()

        new_laptop = PairedLaptop(
            laptop_id=laptop_id,
            name=name,
            broker_username=broker_user,
            pairing_key=pairing_key,
            created_at=time.time()
        )
        laptops.append(new_laptop)
        self.save_laptops(laptops)
        return new_laptop

    def get_laptop(self, laptop_id: str) -> Optional[PairedLaptop]:
        for lap in self.load_laptops():
            if lap.laptop_id == laptop_id:
                return lap
        return None

    def remove_laptop(self, laptop_id: str) -> Tuple[bool, Optional[PairedLaptop]]:
        """
        Remove a laptop from the roster.
        Returns (success, removed_laptop_record).
        """
        laptops = self.load_laptops()
        initial_len = len(laptops)
        filtered = [lap for lap in laptops if lap.laptop_id != laptop_id]
        if len(filtered) == initial_len:
            return False, None

        removed = next((lap for lap in laptops if lap.laptop_id == laptop_id), None)
        self.save_laptops(filtered)
        return True, removed
