#!/usr/bin/env python3
"""Check an editing project's expected media files using local ffprobe."""
import argparse
from fractions import Fraction
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

# Exclude playlist and script demuxers, and disable all network protocols.
FORMATS = "mov,matroska,avi,mpegts,wav,flac,mp3,ogg"
MEDIA_SUFFIXES = frozenset({
    ".mov", ".mp4", ".m4v", ".m4a", ".mkv", ".webm", ".avi", ".ts",
    ".mts", ".m2ts", ".wav", ".flac", ".mp3", ".ogg", ".oga", ".ogv",
})


def positive(value, name):
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


def load_manifest(source):
    def rate(value):
        if type(value) not in (str, int):
            raise ValueError("fps must be a positive integer or a quoted fraction")
        try:
            number = Fraction(value)
        except (ValueError, ZeroDivisionError) as exc:
            raise ValueError("fps must be a positive integer or a quoted fraction") from exc
        if number <= 0:
            raise ValueError("fps must be positive")
        return number

    data = json.loads(source.read_text(encoding="utf-8-sig"))
    if not isinstance(data, dict) or set(data) != {"clips"}:
        raise ValueError("manifest must be an object containing only 'clips'")
    clips = data["clips"]
    if not isinstance(clips, list) or not clips:
        raise ValueError("'clips' must be a non-empty list")
    result = []
    for row in clips:
        if not isinstance(row, dict) or set(row) - {"path", "width", "height", "fps", "sample_rate"}:
            raise ValueError("each clip must specify path and optional width, height, fps, sample_rate")
        name = row.get("path")
        if not isinstance(name, str) or not name.strip() or "\x00" in name:
            raise ValueError("clip path must be a non-empty local relative path")
        path = Path(name)
        if path.is_absolute() or ".." in path.parts or not path.parts:
            raise ValueError(f"clip path must stay under the manifest directory: {name!r}")
        expected = {}
        for field in ("width", "height", "sample_rate"):
            if field in row:
                expected[field] = positive(row[field], field)
        if "fps" in row:
            expected["fps"] = rate(row["fps"])
        result.append((name, path, expected))
    return result


def probe(executable, path):
    command = [
        executable, "-v", "error", "-protocol_whitelist", "file",
        "-format_whitelist", FORMATS, "-show_entries",
        "stream=codec_type,width,height,avg_frame_rate,sample_rate:stream_disposition=attached_pic",
        "-of", "json", "-i", str(path),
    ]
    reply = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True,
                           encoding="utf-8", errors="replace", timeout=15, check=True)
    streams = json.loads(reply.stdout)["streams"]
    video = next((s for s in streams if s.get("codec_type") == "video"
                  and not s.get("disposition", {}).get("attached_pic")), {})
    audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
    if not video and not audio:
        raise ValueError("no video or audio stream found")

    def get_rate(value):
        try:
            return Fraction(value)
        except (ValueError, ZeroDivisionError):
            return None

    actual = {"width": video.get("width"), "height": video.get("height"),
              "fps": get_rate(video.get("avg_frame_rate", "0/0")),
              "sample_rate": int(audio["sample_rate"]) if audio.get("sample_rate") else None}
    return actual


def serial(value):
    return str(value) if isinstance(value, Fraction) else value


def audit(base, clips, ffprobe):
    results = []
    for name, relative, expected in clips:
        row = {"path": name, "actual": {}, "issues": []}
        issues = row["issues"]
        results.append(row)
        try:
            target = (base / relative).resolve(strict=True)
        except FileNotFoundError:
            issues.append({"code": "missing", "message": "file does not exist"})
            continue
        except (OSError, RuntimeError) as exc:
            issues.append({"code": "not-readable", "message": str(exc)})
            continue
        if not target.is_relative_to(base) or not target.is_file():
            issues.append({"code": "not-local-file", "message": "not a regular file under the manifest directory"})
            continue
        try:
            actual = probe(ffprobe, target)
        except subprocess.TimeoutExpired:
            issues.append({"code": "probe-failed", "message": "ffprobe timed out"})
            continue
        except (subprocess.CalledProcessError, ValueError, KeyError) as exc:
            message = exc.stderr.strip().splitlines()[-1] if getattr(exc, "stderr", "").strip() else "could not read media metadata"
            issues.append({"code": "probe-failed", "message": message})
            continue
        row["actual"] = {field: serial(value) for field, value in actual.items()}
        for field, wanted in expected.items():
            value = actual[field]
            if value != wanted:
                issues.append({"code": "mismatch", "field": field, "expected": serial(wanted),
                               "actual": serial(value), "message": f"{field}: expected {wanted}, got {value}"})
    return results


def draft_manifest(root):
    """List visible regular media files without probing or following symlinks."""
    def fail(exc):
        raise exc

    root = root.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("the init path must be a directory")
    rows = []
    for current, directories, filenames in os.walk(root, onerror=fail, followlinks=False):
        folder = Path(current)
        directories[:] = sorted(d for d in directories
                                if not d.startswith(".") and not (folder / d).is_symlink())
        for name in filenames:
            candidate = folder / name
            if (not name.startswith(".") and candidate.suffix.lower() in MEDIA_SUFFIXES
                    and not candidate.is_symlink() and candidate.is_file()):
                rows.append({"path": candidate.relative_to(root).as_posix()})
    if not rows:
        raise ValueError("no supported media filenames found")
    return root, {"clips": sorted(rows, key=lambda row: row["path"])}


def init(root, output):
    folder, document = draft_manifest(root)
    serialized = json.dumps(document, indent=2, ensure_ascii=False) + "\n"
    if output is None:
        sys.stdout.write(serialized)
    else:
        if output.parent.resolve(strict=True) != folder:
            raise ValueError("save the manifest in the scanned directory so paths remain relative")
        # Never replace an existing manifest or follow an output symlink.
        with output.open("x", encoding="utf-8", newline="\n") as destination:
            destination.write(serialized)
    return 0

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("manifest", type=Path, nargs="?", help="existing manifest to check")
    inputs.add_argument("--init", type=Path, metavar="FOLDER", help="draft a manifest for a media folder")
    parser.add_argument("--output", type=Path, help="with --init, create a new file in the scanned folder")
    parser.add_argument("--json", action="store_true", help="emit a JSON report")
    args = parser.parse_args()
    if args.init is None and args.output is not None:
        parser.error("--output requires --init")
    if args.init is not None and args.json:
        parser.error("--init already outputs JSON")
    try:
        if args.init is not None:
            return init(args.init, args.output)
        source = args.manifest.resolve(strict=True)
        clips = load_manifest(source)
        ffprobe = shutil.which("ffprobe")
        if ffprobe is None:
            raise ValueError("ffprobe was not found on PATH; install FFmpeg")
        results = audit(source.parent, clips, ffprobe)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"clipmanifest: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps(results, ensure_ascii=False))
    else:
        for row in results:
            if row["issues"]:
                for issue in row["issues"]:
                    print(f"{row['path']!r}: {issue['code']}: {issue['message']}")
            else:
                print(f"{row['path']!r}: OK")
    return int(any(row["issues"] for row in results))


if __name__ == "__main__":
    sys.exit(main())
