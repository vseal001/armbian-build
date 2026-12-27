#!/usr/bin/env python3
"""Serve files from a directory with HTTP Range support for chunked eMMC flashing."""

import argparse
import http.server
import os
import re
import urllib.parse


class RangeHandler(http.server.SimpleHTTPRequestHandler):
    def send_head(self):
        path = self.translate_path(self.path)
        if os.path.isdir(path):
            return super().send_head()
        if not os.path.isfile(path):
            self.send_error(404)
            return None
        size = os.path.getsize(path)
        ctype = self.guess_type(path)
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        status = 200
        if rng:
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip())
            if not m:
                self.send_error(416, "Invalid Range")
                return None
            s, e = m.group(1), m.group(2)
            if not s and not e:
                self.send_error(416, "Invalid Range")
                return None
            if s:
                start = int(s)
                end = int(e) if e else size - 1
            else:
                start = max(0, size - int(e))
            if start >= size or start > end:
                self.send_response(416)
                self.send_header("Content-Range", f"bytes */{size}")
                self.end_headers()
                return None
            end = min(end, size - 1)
            status = 206
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if status == 206:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        self._range = open(path, "rb")
        self._range.seek(start)
        self._range_remaining = end - start + 1
        return self._range

    def copyfile(self, source, outputfile):
        if hasattr(self, "_range_remaining"):
            remaining = self._range_remaining
            while remaining > 0:
                chunk = source.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                outputfile.write(chunk)
                remaining -= len(chunk)
            return
        super().copyfile(source, outputfile)

    def do_PUT(self):
        rel = urllib.parse.unquote(self.path.lstrip("/"))
        if rel.startswith("_uploads/"):
            rel = rel[len("_uploads/"):]
        if rel.startswith("..") or "/" in rel:
            self.send_error(403)
            return
        dest = os.path.join(self.directory, "_uploads", rel)
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        length = int(self.headers.get("Content-Length", "0"))
        with open(dest, "wb") as out:
            remaining = length
            while remaining > 0:
                chunk = self.rfile.read(min(1024 * 1024, remaining))
                if not chunk:
                    break
                out.write(chunk)
                remaining -= len(chunk)
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, fmt, *args):
        pass


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="/workspace/kc2-images")
    ap.add_argument("--port", type=int, default=18090)
    args = ap.parse_args()
    os.makedirs(args.root, exist_ok=True)
    os.chdir(args.root)
    server = http.server.ThreadingHTTPServer(("0.0.0.0", args.port), RangeHandler)
    print(f"serving {args.root} on :{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
