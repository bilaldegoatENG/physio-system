#!/usr/bin/env python3
"""Kinopsis UNO Q synchronizer for multiple explicitly paired patient accounts.

DOWN  provisions each paired patient locally and copies that patient's approved
      prescriptions from the cloud to the board.
UP    uploads that local patient's completed sessions to the same cloud account.

Each patient's website email/password is stored only in the board's mode-600
configuration file. Accounts are paired explicitly; the agent does not enumerate
or download every account in the cloud.

  python3 sync_agent.py --init          initial setup (one patient)
  python3 sync_agent.py --add-patient   pair another patient account
  python3 sync_agent.py                 run one sync pass
  python3 sync_agent.py --loop 5        run every five minutes
  python3 sync_agent.py --status        show aggregate sync status
"""
import argparse
import getpass
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

CONFIG_PATH = os.environ.get("PHYSIO_SYNC_CONFIG", "/home/arduino/sync-config.json")
STATE_PATH = os.environ.get("PHYSIO_SYNC_STATE", "/home/arduino/sync-state.json")
DEFAULT_CLOUD = "https://physio-backend-b59p.onrender.com/api"
DEFAULT_LOCAL = "http://127.0.0.1:8080/api"
MAX_CLOCK_AHEAD_SECONDS = 240
COPY_STATUSES = ("APPROVED", "ACTIVE", "PAUSED")
STATE_KEYS = ("linked", "assignments", "assignment_status", "uploaded")


class HttpError(Exception):
    def __init__(self, status, body):
        super().__init__("HTTP %s: %s" % (status, body))
        self.status = status
        self.body = body


def log(message):
    print("%s  %s" % (datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ"), message), flush=True)


def call(base, method, path, token=None, body=None, timeout=20):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(base + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        raise HttpError(e.code, e.read().decode(errors="replace")[:500])


def load_json(path, default):
    try:
        with open(path) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save_json(path, obj):
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(obj, f, indent=2)
    os.replace(tmp, path)


def normalize_email(email):
    return (email or "").strip().lower()


def patient_key(email):
    return normalize_email(email)


def configured_patients(cfg):
    patients = cfg.get("patients")
    if isinstance(patients, list):
        return [p for p in patients if isinstance(p, dict) and p.get("email") and p.get("password")]
    # Backward compatibility with the original single-patient configuration.
    if cfg.get("cloud_email") and cfg.get("cloud_password"):
        return [{"email": cfg["cloud_email"], "password": cfg["cloud_password"]}]
    return []


def prepare_state(state, patients):
    """Move the original one-patient state under that patient's key, preserving deduplication."""
    if not isinstance(state.get("patients"), dict):
        legacy = {key: state.pop(key) for key in STATE_KEYS if key in state}
        state["patients"] = {}
        if legacy and patients:
            state["patients"][patient_key(patients[0]["email"])] = legacy
    for patient in patients:
        key = patient_key(patient["email"])
        entry = state["patients"].setdefault(key, {})
        entry.setdefault("linked", False)
        entry.setdefault("assignments", {})
        entry.setdefault("assignment_status", {})
        entry.setdefault("uploaded", {})
    return state


def parse_iso(text):
    text = re.sub(r"(\.\d{6})\d+", r"\1", text.replace("Z", "+00:00"))
    dt = datetime.fromisoformat(text)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def exercise_key(ex):
    """Stable identity of an exercise across databases (numeric IDs differ)."""
    key = ex.get("analyzerKey")
    if key and key != "reference_dtw":
        return "k:" + key
    return "n:" + (ex.get("name") or "").strip().lower()


class Agent:
    def __init__(self, cfg, state):
        self.cfg = cfg
        self.patients = configured_patients(cfg)
        self.state = prepare_state(state, self.patients)
        self.cloud = cfg.get("cloud_url", DEFAULT_CLOUD).rstrip("/")
        self.local = cfg.get("local_url", DEFAULT_LOCAL).rstrip("/")

    def login(self, base, email, password):
        return call(base, "POST", "/auth/login", body={"email": email, "password": password})["token"]

    def local_patient_token(self, patient, cloud_me):
        email, password = patient["email"], patient["password"]
        try:
            return self.login(self.local, email, password)
        except HttpError as e:
            if e.status not in (400, 401, 403):
                raise

        if cloud_me.get("role") != "PATIENT":
            raise HttpError(403, "Only a cloud patient account can be provisioned on the board")
        log("provisioning one paired patient account on the board")
        try:
            call(self.local, "POST", "/auth/register", body={
                "firstName": cloud_me.get("firstName") or "Patient",
                "lastName": cloud_me.get("lastName") or "Board",
                "email": email, "password": password})
        except HttpError as create_error:
            if create_error.status != 409:
                raise
        return self.login(self.local, email, password)

    def run(self):
        if not self.patients:
            log("no patient accounts are paired; run --init or --add-patient")
            return 2
        try:
            health = call(self.cloud, "GET", "/health", timeout=60)
        except (OSError, HttpError) as e:
            log("cloud not reachable, nothing to do (%s)" % e)
            return 0

        try:
            skew = (datetime.now(timezone.utc) - parse_iso(health["time"])).total_seconds()
        except (KeyError, ValueError, TypeError):
            skew = None
            log("could not read the cloud time; uploads will be skipped this pass")
        if skew is not None and abs(skew) > 300:
            log("WARNING: board clock differs from the cloud by %.0f s" % skew)

        try:
            self.ttok = self.login(self.local, self.cfg["local_therapist_email"],
                                   self.cfg["local_therapist_password"])
        except HttpError as e:
            log("local therapist login failed: %s" % e)
            return 2
        except OSError as e:
            log("local backend not reachable: %s" % e)
            return 1

        code = 0
        for patient in self.patients:
            email = patient["email"]
            try:
                ctok = self.login(self.cloud, email, patient["password"])
                cloud_me = call(self.cloud, "GET", "/users/me", ctok)
                if cloud_me.get("role") != "PATIENT":
                    log("paired account is not a patient; skipped")
                    code = 1
                    continue
                ptok = self.local_patient_token(patient, cloud_me)
                pstate = self.state["patients"][patient_key(email)]
                self.sync_down(patient, ctok, ptok, pstate)
                if skew is not None and skew <= MAX_CLOCK_AHEAD_SECONDS:
                    self.sync_up(ctok, ptok, pstate)
                elif skew is not None:
                    log("uploads skipped for one patient because the board clock is %.0f s ahead" % skew)
            except HttpError as e:
                log("sync failed for one paired patient: %s" % e)
                code = 1
            except OSError as e:
                log("network or local backend error for one paired patient: %s" % e)
                code = 1

        save_json(STATE_PATH, self.state)
        return code

    # ------------------------------------------------------------------ DOWN
    def local_exercises(self, patient_token):
        return {exercise_key(e): e for e in call(self.local, "GET", "/exercises", patient_token) or []}

    def ensure_local_exercise(self, cloud_ex, index, cloud_token):
        key = exercise_key(cloud_ex)
        if key in index:
            return index[key]["id"]
        if cloud_ex.get("analyzerKey") != "reference_dtw":
            log("exercise '%s' does not exist on the board; skipping its prescription" % cloud_ex.get("name"))
            return None
        full = call(self.cloud, "GET", "/exercises/%s" % cloud_ex["id"], cloud_token)
        body = {k: full.get(k) for k in ("name", "description", "instructions", "cameraSetup", "bodyRegion",
                                           "defaultReps", "analysisConfig")}
        created = call(self.local, "POST", "/therapist/exercises", self.ttok, body)
        index[key] = created
        log("copied exercise '%s' to the board" % full.get("name"))
        return created["id"]

    def sync_down(self, patient, cloud_token, patient_token, pstate):
        email = patient["email"]
        me = call(self.local, "GET", "/users/me", patient_token)
        pid = me["id"]
        if not pstate["linked"]:
            call(self.local, "POST", "/therapist/patients", self.ttok, {"email": email})
            pstate["linked"] = True

        cloud_list = call(self.cloud, "GET", "/assignments", cloud_token) or []
        index = self.local_exercises(patient_token)
        amap, astat = pstate["assignments"], pstate["assignment_status"]
        seen = set()
        for assignment in cloud_list:
            cid, status = str(assignment["id"]), assignment.get("status")
            seen.add(cid)
            if cid in amap:
                self.propagate_status(cid, status, amap[cid], astat)
                continue
            if status not in COPY_STATUSES:
                continue
            local_ex = self.ensure_local_exercise(assignment["exercise"], index, cloud_token)
            if local_ex is None:
                continue
            body = {"exerciseId": local_ex, "targetReps": assignment.get("targetReps") or 1}
            for key in ("setsPerSession", "sessionsPerWeek", "notes", "durationSeconds", "restSeconds",
                        "startDate", "endDate", "difficulty", "instructions", "safetyInstructions",
                        "expectedProgression"):
                if assignment.get(key) is not None:
                    body[key] = assignment[key]
            created = call(self.local, "POST", "/therapist/patients/%s/assignments" % pid, self.ttok, body)
            call(self.local, "POST", "/therapist/assignments/%s/approve" % created["id"], self.ttok,
                 {"readinessConfirmed": True, "note": "Copied from cloud prescription %s" % cid})
            if status == "PAUSED":
                call(self.local, "PUT", "/therapist/assignments/%s/status" % created["id"], self.ttok,
                     {"status": "PAUSED"})
            amap[cid], astat[cid] = created["id"], status
            log("copied one approved prescription to the board")

        for cid in [key for key in amap if key not in seen and astat.get(key) != "RETIRED"]:
            call(self.local, "PUT", "/therapist/assignments/%s/status" % amap[cid], self.ttok,
                 {"status": "DISCONTINUED"})
            astat[cid] = "RETIRED"
            log("a cloud prescription was discontinued on the board")

    def propagate_status(self, cloud_id, status, local_id, status_map):
        old = status_map.get(cloud_id)
        if status == old or status not in ("ACTIVE", "APPROVED", "PAUSED") or old == "RETIRED":
            return
        target = "PAUSED" if status == "PAUSED" else "ACTIVE"
        call(self.local, "PUT", "/therapist/assignments/%s/status" % local_id, self.ttok, {"status": target})
        status_map[cloud_id] = status
        log("a cloud prescription status was updated on the board")

    # ------------------------------------------------------------------ UP
    def sync_up(self, cloud_token, patient_token, pstate):
        local_by_id = {e["id"]: exercise_key(e) for e in self.local_exercises(patient_token).values()}
        cloud_by_key = {exercise_key(e): e["id"] for e in call(self.cloud, "GET", "/exercises", cloud_token) or []}
        reverse = {local_id: int(cloud_id) for cloud_id, local_id in pstate["assignments"].items()}
        uploaded = pstate["uploaded"]
        for session in call(self.local, "GET", "/sessions", patient_token) or []:
            if session.get("status") != "COMPLETED" or not session.get("startedAt"):
                continue
            client_id = session.get("clientSessionId") or "uno-%s-%s" % (
                session["id"], hashlib.sha1(session["startedAt"].encode()).hexdigest()[:10])
            client_id = client_id[:64]
            if client_id in uploaded:
                continue
            cloud_exercise = cloud_by_key.get(local_by_id.get(session["exerciseId"]))
            if cloud_exercise is None:
                uploaded[client_id] = "rejected: exercise unknown in the cloud"
                log("one session was skipped because its exercise is unknown in the cloud")
                continue
            cloud_assignment = None
            if session.get("assignmentId") is not None:
                cloud_assignment = reverse.get(session["assignmentId"])
                if cloud_assignment is None:
                    uploaded[client_id] = "rejected: prescription not from the cloud"
                    log("one session was skipped because its prescription was not copied from the cloud")
                    continue
            body = self.build_upload(session, client_id, cloud_exercise, cloud_assignment, patient_token)
            try:
                call(self.cloud, "POST", "/sessions/sync", cloud_token, body)
                uploaded[client_id] = "ok"
                log("one completed session uploaded")
            except HttpError as e:
                if 400 <= e.status < 500 and e.status not in (401, 408, 429):
                    uploaded[client_id] = "rejected: %s" % e.body[:120]
                    log("a session was rejected by the cloud: %s" % e.body[:160])
                else:
                    raise

    def build_upload(self, session, client_id, cloud_exercise, cloud_assignment, patient_token):
        report = call(self.local, "GET", "/sessions/%s/report" % session["id"], patient_token) or {}
        events = call(self.local, "GET", "/sessions/%s/events" % session["id"], patient_token) or []
        mistakes = report.get("commonMistakes") or []
        payload_events = [{
            "eventUid": hashlib.sha1(("%s:%s" % (client_id, e["sequenceNo"])).encode()).hexdigest(),
            "sequenceNo": e["sequenceNo"], "eventTimestamp": e["eventTimestamp"],
            "eventType": e["eventType"], "errorCode": e.get("errorCode"), "jointName": e.get("jointName"),
            "value": e.get("value"), "message": e.get("message"), "repNumber": e.get("repNumber")}
            for e in events[:2000]]
        rounds = report.get("totalReps") if report.get("totalReps") is not None else (session.get("roundsCompleted") or 0)
        return {
            "clientSessionId": client_id, "exerciseId": cloud_exercise, "assignmentId": cloud_assignment,
            "roundsRequested": max(1, min(200, session.get("roundsRequested") or 1)),
            "startedAt": session["startedAt"], "endedAt": session.get("endedAt"),
            "summary": {
                "roundsCompleted": rounds, "correctReps": report.get("correctReps"),
                "durationSeconds": min(86400, report.get("durationSeconds") or session.get("durationSeconds") or 0),
                "errorCounts": {m["code"]: m["count"] for m in mistakes if m.get("code")},
                "errorMessages": {m["code"]: m["message"] for m in mistakes if m.get("code") and m.get("message")},
                "metrics": report.get("metrics"), "events": payload_events}}


def init_config():
    if os.path.exists(CONFIG_PATH):
        print("Configuration already exists. Use --add-patient to add another account without replacing it.")
        return 2
    print("Pair the board with a cloud patient account. Add more later with --add-patient.")
    print("Patient passwords are saved only in %s (mode 600)." % CONFIG_PATH)
    email = normalize_email(input("Patient email (website account): "))
    patient = {"email": email, "password": getpass.getpass("Patient password: ")}
    cfg = {
        "cloud_url": input("Cloud API [%s]: " % DEFAULT_CLOUD).strip() or DEFAULT_CLOUD,
        "local_url": DEFAULT_LOCAL,
        "patients": [patient],
        "local_therapist_email": input("Local therapist email on the board [therapist@demo.local]: ").strip()
                                  or "therapist@demo.local",
        "local_therapist_password": getpass.getpass("Local therapist password: "),
    }
    save_json(CONFIG_PATH, cfg)
    print("Saved. Run --add-patient for each additional patient account allowed on this board.")


def add_patient_config():
    cfg = load_json(CONFIG_PATH, None)
    if not cfg:
        print("No configuration. Run --init first.")
        return 2
    patients = configured_patients(cfg)
    email = normalize_email(input("Additional patient email (website account): "))
    if not email:
        print("Email cannot be empty.")
        return 2
    if any(patient_key(p["email"]) == patient_key(email) for p in patients):
        print("That patient is already paired.")
        return 2
    password = getpass.getpass("Patient password: ")
    if not password:
        print("Password cannot be empty.")
        return 2
    patients.append({"email": email, "password": password})
    cfg.pop("cloud_email", None)
    cfg.pop("cloud_password", None)
    cfg["patients"] = patients
    save_json(CONFIG_PATH, cfg)
    print("Patient paired. The next sync will create the local kiosk account and copy approved prescriptions.")
    return 0


def show_status(cfg, state):
    patients = configured_patients(cfg)
    patient_states = state.get("patients") if isinstance(state.get("patients"), dict) else {}
    if not patient_states and patients:
        patient_states = {patient_key(patients[0]["email"]): state}
    assignments = sum(len(s.get("assignments", {})) for s in patient_states.values())
    uploaded = [v for s in patient_states.values() for v in s.get("uploaded", {}).values()]
    done = sum(1 for value in uploaded if value == "ok")
    rejected = [value for value in uploaded if value != "ok"]
    print("patients paired: %d, prescriptions copied: %d, sessions uploaded: %d, rejected: %d" %
          (len(patients), assignments, done, len(rejected)))
    for value in rejected:
        print("  -", value)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--init", action="store_true")
    parser.add_argument("--add-patient", action="store_true")
    parser.add_argument("--status", action="store_true")
    parser.add_argument("--loop", type=int, metavar="MINUTES")
    args = parser.parse_args(argv)
    if args.init:
        return init_config()
    if args.add_patient:
        return add_patient_config()
    cfg = load_json(CONFIG_PATH, None)
    if not cfg:
        print("No configuration. Run:  python3 %s --init" % sys.argv[0])
        return 2
    state = load_json(STATE_PATH, {})
    if args.status:
        show_status(cfg, state)
        return 0
    while True:
        code = Agent(cfg, state).run()
        if not args.loop:
            return code
        time.sleep(args.loop * 60)


if __name__ == "__main__":
    sys.exit(main())
