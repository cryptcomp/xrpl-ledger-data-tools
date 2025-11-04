import json
import os
import tempfile
import time
import urllib.request
import urllib.error

# --- Configuration ---
XRPL_SERVER_URL = "https://s1.ripple.com:51234"
#This is a sample ledger number from very early times.
LEDGER_INDEX = 3257000
MAX_LIMIT = 256
DATA_FILENAME = f"xrpl_ledger_state_{LEDGER_INDEX}.json"
CHECKPOINT_FILENAME = f"checkpoint_{LEDGER_INDEX}.json"

REQUEST_TIMEOUT = 30
RETRY_MAX = 6
RETRY_BASE_SLEEP = 1.0
SLEEP_BETWEEN_PAGES = 0.5

def _short(v):
    try:
        s = json.dumps(v, separators=(",", ":"))
        return s[:48] + ("…" if len(s) > 48 else "")
    except Exception:
        return str(v)[:48] + "…"

def _atomic_write_json(path, obj):
    d = os.path.dirname(os.path.abspath(path)) or "."
    with tempfile.NamedTemporaryFile("w", dir=d, delete=False) as tmp:
        json.dump(obj, tmp)
        tmp.flush()
        os.fsync(tmp.fileno())
        tmp_path = tmp.name
    os.replace(tmp_path, path)

def load_checkpoint():
    if os.path.exists(CHECKPOINT_FILENAME):
        try:
            with open(CHECKPOINT_FILENAME, "r") as f:
                cp = json.load(f)
            marker = cp.get("marker")
            total = int(cp.get("total_collected", 0))
            print(f"RESUMING: marker={_short(marker)} total_collected={total}")
            return marker, total
        except Exception:
            print("WARNING: Corrupt checkpoint. Starting fresh.")
    return None, 0

def save_checkpoint(marker, total_collected):
    _atomic_write_json(CHECKPOINT_FILENAME, {"marker": marker, "total_collected": total_collected})

def ensure_data_file_initialized(is_first_run):
    if is_first_run:
        if os.path.exists(DATA_FILENAME):
            choice = input(f"WARNING: '{DATA_FILENAME}' exists. Overwrite? (y/n): ")
            if choice.lower() != "y":
                print("Aborting download.")
                raise SystemExit(1)
            os.remove(DATA_FILENAME)
        with open(DATA_FILENAME, "w", encoding="utf-8") as f:
            f.write("[\n")
            f.flush()
            os.fsync(f.fileno())
    else:
        if not os.path.exists(DATA_FILENAME):
            print("WARNING: Checkpoint exists but data file is missing. Restarting from scratch.")
            _atomic_write_json(CHECKPOINT_FILENAME, {"marker": None, "total_collected": 0})
            with open(DATA_FILENAME, "w", encoding="utf-8") as f:
                f.write("[\n")
                f.flush()
                os.fsync(f.fileno())

def append_entries(entries, total_collected):
    if not entries:
        return
    with open(DATA_FILENAME, "a", encoding="utf-8") as f:
        need_comma = total_collected > 0
        for i, entry in enumerate(entries):
            if need_comma or i > 0:
                f.write(",\n")
            f.write(json.dumps(entry, indent=2))
        f.flush()
        os.fsync(f.fileno())

def finalize_data_file():
    try:
        with open(DATA_FILENAME, "a", encoding="utf-8") as f:
            f.write("\n]\n")
            f.flush()
            os.fsync(f.fileno())
        print(f"Data file '{DATA_FILENAME}' finalized.")
        return True
    except Exception as e:
        print(f"ERROR finalizing data file: {e}")
        return False

def post_json_with_retries(url, payload, timeout=REQUEST_TIMEOUT):
    body = json.dumps(payload).encode("utf-8")
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "User-Agent": "xrpl-ledger-fetch/1.0",
    }
    sleep = RETRY_BASE_SLEEP
    for attempt in range(1, RETRY_MAX + 1):
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                return json.loads(raw.decode("utf-8"))
        except urllib.error.HTTPError as e:
            status = e.code
            if status == 429 or 500 <= status <= 599:
                if attempt == RETRY_MAX:
                    raise
                print(f"HTTP {status} (attempt {attempt}/{RETRY_MAX}). Retrying in {sleep:.1f}s…")
                time.sleep(sleep)
                sleep = min(sleep * 2, 30.0)
                continue
            raise
        except (urllib.error.URLError, TimeoutError) as e:
            if attempt == RETRY_MAX:
                raise
            print(f"Network error (attempt {attempt}/{RETRY_MAX}): {e}. Retrying in {sleep:.1f}s…")
            time.sleep(sleep)
            sleep = min(sleep * 2, 30.0)
    raise RuntimeError("Exhausted retries")

def download_ledger_state():
    marker, total_collected = load_checkpoint()
    is_first_run = total_collected == 0
    ensure_data_file_initialized(is_first_run)

    print(f"Starting download for XRPL Ledger: {LEDGER_INDEX}. Saving to '{DATA_FILENAME}'…")

    page_no = 0
    download_complete = False

    try:
        while True:
            page_no += 1
            payload = {
                "method": "ledger_data",
                "params": [{
                    "ledger_index": LEDGER_INDEX,
                    "binary": False,
                    "limit": MAX_LIMIT,
                }]
            }
            if marker is not None:
                payload["params"][0]["marker"] = marker

            try:
                data = post_json_with_retries(XRPL_SERVER_URL, payload, timeout=REQUEST_TIMEOUT)
            except Exception as e:
                print("\n--- HTTP Error ---")
                print(f"An error occurred during the request: {e}")
                break

            if "result" not in data:
                print(f"Malformed response (no 'result'): {_short(data)}")
                break

            result = data["result"]
            if "error" in result:
                print(f"XRPL error: {result.get('error')} - {result.get('error_message')}")
                break

            entries = result.get("state", []) or []
            marker = result.get("marker", None)

            if entries:
                append_entries(entries, total_collected)
                total_collected += len(entries)
                save_checkpoint(marker, total_collected)
                print(f"Page {page_no}: +{len(entries)} (total {total_collected}) next_marker={_short(marker)}")
            else:
                print(f"Page {page_no}: 0 entries next_marker={_short(marker)}")

            if marker is None:
                download_complete = True
                break

            time.sleep(SLEEP_BETWEEN_PAGES)

    except KeyboardInterrupt:
        print("\n--- Download Interrupted by User ---")

    finally:
        if download_complete:
            if finalize_data_file():
                try:
                    os.remove(CHECKPOINT_FILENAME)
                except FileNotFoundError:
                    pass
                status = "Download Complete"
            else:
                status = "Complete but failed to finalize JSON; left open array."
        else:
            status = "Download Interrupted"

        print("\n" + "="*50)
        print(f"{status} for Ledger {LEDGER_INDEX}!")
        print(f"Total entries collected: {total_collected}")
        print(f"Last marker: { _short(marker) }")
        print("="*50)

if __name__ == "__main__":
    download_ledger_state()
