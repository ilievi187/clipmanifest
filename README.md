# ClipManifest

Offline preflight checks for video edits: find missing footage and flag mismatched
resolution, average frame rate or audio sample rate before opening the editor.
ClipManifest never changes your source files or converts media.

## Usage

Requires Python 3.9+ and `ffprobe` from FFmpeg on PATH. Create a JSON manifest
beside your footage directories (see [example](examples/project.json)). Each
entry has a path relative to the manifest and optional expected metadata.
Omitted properties are not checked. Use a quoted fraction for fractional rates,
e.g. `"30000/1001"` for NTSC-style 29.97 fps. Audio rate is in Hz.

```sh
python3 clipmanifest.py /path/to/project.json
python3 clipmanifest.py /path/to/project.json --json
python3 -m unittest discover -s tests -v
```

It checks the first non-cover-art video and first audio stream. Width and height
are stored dimensions, not display dimensions after rotation. Frame rate is the
stream's average, not a check for constant frame pacing. It supports common
editing containers (MOV/MP4, MKV/WebM, AVI, MPEG-TS, WAV, FLAC, MP3 and Ogg).
Other formats may be rejected. Paths escaping the project directory and
network protocols are rejected. The JSON report includes project filenames;
review it before sharing.

### Start from an existing media folder

```sh
python3 clipmanifest.py --init ./my-edit --output ./my-edit/project.json
python3 clipmanifest.py ./my-edit/project.json
```

This recursively lists files with supported media extensions. It skips hidden
files, hidden directories, and symlinks, and does not probe or modify any
footage. Add expected metadata to the resulting manifest before auditing.
Omit `--output` to print a preview. An output file must be inside the scanned
folder (at its root), and an existing file is never overwritten.

Exit codes: **0** every item passes, **1** a file is missing, unprobeable or
mismatched, **2** input/tool failure. Integration tests need `ffmpeg` and
`ffprobe`; they generate tiny synthetic media and remove it afterward.

## Support

If this project saves you time, you can [buy me a coffee](https://buymeacoffee.com/aurorauap) to support its development.

## License

[MIT](LICENSE).
