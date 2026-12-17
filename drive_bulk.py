"""Process one PDF at a time from mounted Drive or a dedicated rclone remote."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import uuid

import converter as c

HERE = Path(__file__).resolve().parent
INBOX, PILOT, READY, REVIEW, REPORT = (
    "01 - Updated Originals", "02 - Pilot", "03 - Website Ready", "04 - Review", "05 - Reports")


class Store:
    def __init__(self, root):
        self.root = root.rstrip("/")
        self.remote = self.root.startswith("pdfdrive:")

    def path(self, key):
        return self.root + "/" + key

    def command(self, *args):
        return subprocess.run(["rclone", *args], capture_output=True, check=True).stdout

    def inputs(self):
        if self.remote:
            rows = json.loads(self.command("lsjson", self.path(INBOX), "-R", "--files-only"))
            return [r["Path"] for r in rows if r["Path"].lower().endswith(".pdf")]
        base = Path(self.path(INBOX))
        return [p.relative_to(base).as_posix() for p in base.rglob("*")
                if p.is_file() and p.suffix.lower() == ".pdf" and not p.is_symlink()]

    def get(self, key, dest):
        if self.remote:
            self.command("copyto", self.path(key), str(dest))
        else:
            shutil.copyfile(self.path(key), dest)

    def put(self, source, key):
        if key.split("/")[0] not in (PILOT, READY, REVIEW, REPORT):
            raise ValueError("Invalid destination")
        if self.remote:
            self.command("copyto", str(source), self.path(key), "--immutable", "--checksum")
        else:
            out = Path(self.path(key))
            out.parent.mkdir(parents=True, exist_ok=True)
            with out.open("xb") as f, source.open("rb") as src:
                shutil.copyfileobj(src, f)

    def read(self, key):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "data"
            self.get(key, p)
            return json.loads(p.read_text())


def checked(names):
    seen = set()
    for name in names:
        if (any(s in ("", ".", "..") for s in name.split("/"))
                or re.search(r'[\\:\x00-\x1f]', name) or name.casefold() in seen):
            raise ValueError("Duplicate or unsafe PDF path. Check the originals folder.")
        seen.add(name.casefold())
    if not seen:
        raise ValueError("No PDFs found in 01 - Updated Originals")
    return sorted(names, key=str.casefold)


def sample(names, settings):
    pools = [[n for n in names if c.profile_for(Path(n), settings) == profile]
             for profile in ("installation", "parts")]
    picked = []
    while any(pools) and len(picked) < settings["pilot_limit"]:
        for pool in pools:
            if pool and len(picked) < settings["pilot_limit"]:
                picked.append(pool.pop(len(pool)//2))
    return picked


def approval(store, run, fingerprint, settings):
    if not re.fullmatch(r"pilot-[a-f0-9]{12}", run):
        raise ValueError("Enter the reviewed pilot ID")
    data = store.read(f"{REPORT}/{run}/summary.json")
    rows = [r for r in data["files"] if r["result"] == "PASS"]
    if (data["id"] != run or data["fingerprint"] != fingerprint or not data["complete"]
            or len({r["source_sha256"] for r in rows}) < settings["minimum_pilot_passes"]
            or {r["profile"] for r in rows} != {"installation", "parts"}):
        raise ValueError("Need a matching completed pilot with ten distinct passes across both types")
    with tempfile.TemporaryDirectory() as d:
        for row in rows:
            checked([row["filename"]])
            p = Path(d) / uuid.uuid4().hex
            store.get(f"{PILOT}/{run}/" + row["filename"], p)
            if c.sha256_file(p) != row["output_sha256"]:
                raise ValueError("Pilot PDF changed")


def convert(store, name, run, settings, pilot, previous=None):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        source = root / "input.pdf"
        store.get(INBOX + "/" + name, source)
        if previous and previous["source_sha256"] == c.sha256_file(source):
            cached = root / "cached.pdf"
            try:
                store.get(previous["output"], cached)
            except (OSError, subprocess.CalledProcessError):
                pass
            if cached.exists() and c.sha256_file(cached) == previous["output_sha256"]:
                row = dict(previous, output=READY + "/" + run + "/" + name, reused=True)
                store.put(cached, row["output"])
                verify = root / "check.pdf"
                store.get(row["output"], verify)
                if c.sha256_file(verify) != row["output_sha256"]:
                    raise IOError("Reuse verification failed")
                return row
        c.create_folders(root)
        (root / "REPORTS" / run).mkdir()
        row = c.process_file(source, Path(name), root, run, settings, "pilot" if pilot else "bulk")
        folder = (PILOT if pilot else READY) if row["result"] == "PASS" else REVIEW
        row["output"] = folder + "/" + run + "/" + name
        local = ("PILOT PDFs" if pilot else "WEBSITE PDFs") if row["result"] == "PASS" else "REVIEW"
        pdf = root / local / run / name
        store.put(pdf, row["output"])
        check = root / "verify.pdf"
        store.get(row["output"], check)
        if c.sha256_file(check) != row["output_sha256"]:
            raise IOError("Output verification failed")
        return row


def save(store, data, label):
    with tempfile.TemporaryDirectory() as tmp:
        p = Path(tmp) / label
        c.write_json(p, data)
        key = REPORT + "/" + data["id"] + "/" + label
        store.put(p, key + ".json")
        cols = ["filename", "result", "profile", "original_bytes", "website_bytes",
                "original_annotations", "website_annotations", "notes", "output"]
        with p.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(cols)
            for r in data["files"]:
                w.writerow([c.safe_csv(str(r.get(k, "")).lstrip()) for k in cols])
        store.put(p, key + ".csv")


def run(store, mode="pilot", reviewed="", confirmed=False, resume=""):
    settings = c.load_settings(HERE)
    fingerprint = c.fingerprint(HERE, settings) + c.sha256_file(Path(__file__))
    names = checked(store.inputs())
    if mode == "pilot":
        names = sample(names, settings)
    elif mode == "bulk" and confirmed:
        approval(store, reviewed, fingerprint, settings)
    else:
        raise ValueError("Confirm device checks before bulk conversion")
    cache = {}
    if resume:
        if mode != "bulk" or not re.fullmatch(r"bulk-[a-f0-9]{12}/(summary|checkpoint-[0-9]+)", resume):
            raise ValueError("Expected bulk-ID/summary or bulk-ID/checkpoint-N")
        prior = store.read(REPORT + "/" + resume + ".json")
        if prior["id"] != resume.split("/")[0] or prior["fingerprint"] != fingerprint:
            raise ValueError("Prior conversion version mismatch")
        for row in prior["files"]:
            name = row["filename"]
            if row["result"] == "PASS" and row["output"] == READY + "/" + prior["id"] + "/" + name:
                cache[name] = row
    run_id = mode + "-" + uuid.uuid4().hex[:12]
    print(run_id, len(names), "PDFs", flush=True)
    data = dict(id=run_id, fingerprint=fingerprint, complete=False, files=[], pilot=reviewed)
    for i, name in enumerate(names, 1):
        try:
            row = convert(store, name, run_id, settings, mode == "pilot", cache.get(name))
        except Exception as e:
            row = dict(filename=name, result="ERROR", notes=[type(e).__name__])
        data["files"].append(row)
        print(i, "/", len(names), row["result"], flush=True)
        if i % 20 == 0:
            save(store, data, f"checkpoint-{i}")
    data["complete"] = True
    save(store, data, "summary")
    if any(r["result"] == "ERROR" for r in data["files"]):
        raise RuntimeError("File errors. Inspect the report before using any output.")
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root")
    parser.add_argument("mode", choices=["pilot", "bulk"])
    parser.add_argument("--reviewed", default="")
    parser.add_argument("--confirmed", action="store_true")
    parser.add_argument("--resume", default="")
    args = parser.parse_args()
    run(Store(args.root), args.mode, args.reviewed, args.confirmed, args.resume)
