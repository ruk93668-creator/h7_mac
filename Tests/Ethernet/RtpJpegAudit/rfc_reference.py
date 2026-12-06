"""Extract only the numerical reference vectors from RFC 2435 Appendix A/B."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

SOURCE = "https://www.rfc-editor.org/rfc/rfc2435.txt"
RFC_SHA256 = "9893962b86f1b129b822aa482a2bc30a7aafb98de284c138b2489965fe20473d"
TABLES = {"00": "lum_dc", "10": "lum_ac", "01": "chm_dc", "11": "chm_ac"}


def extract_array(source_text, name):
    match = re.search(r"\b" + name + r"\[\s*\d*\s*\]\s*=\s*\{([^}]+)\};", source_text)
    if not match:
        raise ValueError(f"RFC array missing: {name}")
    return bytes(int(item.strip(), 0) for item in match[1].split(",") if item.strip())


def reference(raw):
    if sha256(raw).hexdigest() != RFC_SHA256:
        raise ValueError("Unexpected RFC Editor text SHA-256")
    text = "\n".join(line for line in raw.decode("ascii").splitlines()
                     if not line.lstrip().startswith(("Berc, et. al.", "RFC 2435 ")))
    huffman = {}
    for selector, name in TABLES.items():
        counts = extract_array(text, name + "_codelens")
        symbols = extract_array(text, name + "_symbols")
        if len(counts) != 16 or sum(counts) != len(symbols):
            raise ValueError(f"Invalid reference table {name}")
        huffman[selector] = {
            "name": name, "counts_hex": counts.hex(), "symbols_hex": symbols.hex(),
            "complete_dht_table_hex": selector + counts.hex() + symbols.hex(),
        }
    return {
        "source": SOURCE, "source_sha256": RFC_SHA256,
        "attribution": "RFC 2435, Berc et al., October 1998, Appendix A and B; Internet Society (1998).",
        "huffman": huffman,
        "appendix_a_quantizers_row_major_hex": [
            extract_array(text, "jpeg_luma_quantizer").hex(),
            extract_array(text, "jpeg_chroma_quantizer").hex(),
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("rfc_text", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = reference(args.rfc_text.read_bytes())
    with args.output.open("x", encoding="utf-8", newline="\n") as output:
        json.dump(result, output, indent=2)
        output.write("\n")


if __name__ == "__main__":
    main()
