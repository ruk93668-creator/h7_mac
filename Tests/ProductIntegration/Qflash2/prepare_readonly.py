"""Prepare an isolated QF2 read-only Keil project from the frozen source."""
import argparse
import io
from pathlib import Path
import subprocess
import tarfile

BASE = "3c314bed3940343b92400a89a75431044f9022e6"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", type=Path, required=True)
args = parser.parse_args()
repo = Path(__file__).resolve().parents[3]
output = args.output.resolve()
output.mkdir(parents=True, exist_ok=False)
archive = subprocess.check_output(["git", "archive", "--format=tar", BASE], cwd=repo)
with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
    members = [member for member in tar if member.name.split("/")[0] in
               ("CM7", "CM4", "Common", "Drivers", "Middlewares", "ThirdParty", "MDK-ARM", "Board")]
    tar.extractall(output, members=members, filter="data")
source = output / "CM7/ApplicationV3/Tasks/product_control.c"
text = source.read_text(encoding="utf8")
text = text.replace('#include "product_control.h"', '#include "product_control.h"\n#include "bsp_qspi.h"', 1)
anchor = "void AppV3_ProductControlPoll(void)\n{"
if text.count(anchor) != 1:
    raise ValueError("Unexpected Control entry")
text = text.replace(anchor, "static void Qf2_ReadCapture(void);\n\n" + anchor + "\n    Qf2_ReadCapture();", 1)
text += "
" + (Path(__file__).parent / "read_capture.inc").read_text(encoding="utf8")
source.write_text(text, encoding="utf8")
print(output / "MDK-ARM/h7_mac.uvprojx")
