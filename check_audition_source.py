"""Build and verify the frozen source performance through the original HTTP endpoints."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from desk.dispatch import post_json
from lesson.http import serve
from seed import read_examples


FIXTURE = Path(__file__).resolve().parent / "examples" / "audition.json"


def request(port, path, body):
    status, result = post_json(port, path, body)
    if status != 200:
        raise RuntimeError(f"{path} returned {status}: {result}")
    return result


def check(label, actual, expected):
    if actual != expected:
        raise RuntimeError(f"{label}: expected {expected!r}, got {actual!r}")


def build_source(port, score, source):
    request(port, "/score/release", score)
    request(port, "/lesson/open", source["open"])
    for number, body in enumerate(source["actions"], start=1):
        receipt = request(port, "/desk/action", body)
        check(body["request"], (receipt["status"], receipt["acceptance"], receipt["output_ids"]),
              ("applied", number, [number]))
    return request(port, "/lesson/close", source["close"])["record"]


def verify_source(port, record_id, source):
    result = request(port, "/review/read", {"record": record_id})
    check("record identity", (result["lesson"], result["request"]),
          (source["open"]["lesson"], source["close"]["request"]))
    edges = [(row["number"], row["pitch"], row["kind"], row["request"]) for row in result["timeline"]]
    check("source edges", edges, [(1, 60, "on", "D1"), (2, 62, "on", "D2"),
                                  (3, 60, "off", "T1"), (4, 62, "off", "T2")])
    pairs = [(row["pitch"], row["on_number"], row["off_number"]) for row in result["pairs"]]
    check("source pairs", pairs, [(60, 1, 3), (62, 2, 4)])
    return result


def main():
    source = json.loads(FIXTURE.read_text(encoding="utf-8"))["source"]
    score, _ = read_examples()
    with TemporaryDirectory(prefix="classroom-audition-source-") as directory:
        with serve(directory) as live:
            record_id = build_source(live.office_port, score, source)
        with serve(directory) as live:
            record = verify_source(live.office_port, record_id, source)
    print(json.dumps(record, ensure_ascii=False, sort_keys=True))


if __name__ == "__main__":
    main()
