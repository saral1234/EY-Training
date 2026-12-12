"""
Progress + proof codes, shared by every lab.

Every lab run writes  submissions/day<N>/<LAB>.json  (pass OR fail — the trainer
sees attempts too). When you pass, you get a proof code to paste into the
Quest page to unlock the next level.

Do not edit the JSON files by hand. Re-run the lab instead.
"""
from __future__ import annotations

import json
import re
import socket
import sys
from datetime import datetime, timezone
from pathlib import Path

from .llm import METER, usd_cost, CHAT_MODEL, EMBED_MODEL

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "student_config.json"
SALT = "EYDEC26"


def _fnv(text: str) -> int:
    h = 0x811C9DC5
    for b in text.encode("utf-8"):
        h ^= b
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


def _b36(n: int) -> str:
    chars = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    s = ""
    while n:
        n, r = divmod(n, 36)
        s = chars[r] + s
    return (s or "0").rjust(5, "0")[-5:]


def day_salt(day: int = 1) -> str:
    """Each day has its own salt, so a Day 1 code never works on a Day 2 page."""
    return SALT if day == 1 else f"{SALT}-D{day}"


def proof_code(student_id: str, lab: str, tier: str, day: int = 1) -> str:
    """tier: 'B' = basic, 'S' = stretch.  Same formula as the Quest page."""
    return f"{lab}{tier}-" + _b36(_fnv(f"{student_id.strip().lower()}|{lab}|{tier}|{day_salt(day)}"))


def _vm_id():
    """Lab VMs are named hgenai01..hgenai31 — that name is your ID for the whole course."""
    host = socket.gethostname().lower().split(".")[0]
    return host if re.fullmatch(r"hgenai\d{2}", host) else ""


def load_student():
    """Reads student_config.json. If it is missing, asks your name once and saves it."""
    if CONFIG.exists():
        cfg = json.loads(CONFIG.read_text(encoding="utf-8"))
        if cfg.get("student_name") and cfg.get("student_id"):
            return cfg
    sid = _vm_id()
    if not sys.stdin.isatty():
        if sid:
            return {"student_name": sid, "student_id": sid}
        sys.exit("student_config.json is missing. Run:  python setup_check.py")
    print("\nFirst time here — saved to student_config.json.")
    name = input("  Your full name: ").strip() or sid
    if not sid:
        sid = input("  Your lab VM name (e.g. hgenai07): ").strip().lower()
        if not re.fullmatch(r"hgenai\d{2}", sid):
            sys.exit("Use the VM name from your login link, e.g. hgenai07. Run again.")
    cfg = {"student_name": name, "student_id": sid}
    CONFIG.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return cfg


def save_result(day: int, lab: str, title: str, basic: bool, stretch: bool,
                checks: dict, details: dict | None = None, express: bool = False):
    cfg = load_student()
    record = {
        "schema": "ey-lab-v1",
        "student_name": cfg["student_name"],
        "student_id": cfg["student_id"],
        "day": day,
        "lab": lab,
        "title": title,
        "basic_pass": bool(basic),
        "stretch_pass": bool(stretch),
        "express": bool(express),
        "checks": checks,
        "tokens": dict(METER),
        "usd_estimate": usd_cost(),
        "models": {"chat": CHAT_MODEL, "embed": EMBED_MODEL},
        "ran_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "details": details or {},
    }
    out_dir = ROOT / "submissions" / f"day{day}"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{lab}.json"

    # Keep the best result: a later failed run never wipes an earlier pass.
    if out.exists():
        try:
            old = json.loads(out.read_text(encoding="utf-8"))
            record["basic_pass"] = record["basic_pass"] or old.get("basic_pass", False)
            record["stretch_pass"] = record["stretch_pass"] or old.get("stretch_pass", False)
            record["attempts"] = old.get("attempts", 1) + 1
            record["express"] = record["express"] and old.get("express", True)
            for k, v in old.get("tokens", {}).items():  # token usage is cumulative across runs
                record["tokens"][k] = record["tokens"].get(k, 0) + v
            record["usd_estimate"] = round(record["usd_estimate"] + old.get("usd_estimate", 0), 6)
            record["details"] = {**old.get("details", {}), **record["details"]}
        except Exception:
            record["attempts"] = 1
    else:
        record["attempts"] = 1
    out.write_text(json.dumps(record, indent=2), encoding="utf-8")

    gh = cfg["student_id"]
    line = "=" * 62
    print(f"\n{line}\n  {lab} · {title}")
    for k, v in checks.items():
        print(f"   {'✅' if v else '❌'}  {k}")
    print(line)
    if record["basic_pass"]:
        print(f"  BASIC PASSED → code:  {proof_code(gh, lab, 'B', day)}")
    else:
        print("  Basic not passed yet — fix the ❌ items above, save the file, run again.")
    if record["stretch_pass"]:
        print(f"  EXTRA CHALLENGE PASSED → code:  {proof_code(gh, lab, 'S', day)}")
    print(f"  Tokens: {METER['prompt_tokens']} in / {METER['completion_tokens']} out / "
          f"{METER['embedding_tokens']} embed  ≈ ${usd_cost():.4f}")
    print(f"  Saved: {out.relative_to(ROOT)}")
    if record["basic_pass"] or record["stretch_pass"]:
        print("  NEXT:")
        print("   1. Select the code above with the mouse, right-click, Copy")
        print(f"   2. Go to Chrome, Day {day} Quest page, Level {lab[1:]}, the '🧪 Lab' box")
        print("   3. Paste it in the Basic box (or Extra challenge box) and click Verify")
    print(line)
    return record
