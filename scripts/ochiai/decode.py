"""Print a BugsInPy text file as UTF-8 with LF endings (some files are UTF-16 or use CRLF)."""
import sys

data = open(sys.argv[1], "rb").read()
enc = "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "utf-8-sig"
sys.stdout.write(data.decode(enc, "replace").replace("\r", ""))
