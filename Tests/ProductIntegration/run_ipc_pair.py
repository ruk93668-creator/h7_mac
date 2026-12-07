"""Build ARMCC5 client/server images and execute both against one emulated mailbox."""

import argparse
import hashlib
import json
from pathlib import Path
import subprocess

from elftools.elf.elffile import ELFFile
from unicorn import Uc, UC_ARCH_ARM, UC_MODE_MCLASS, UC_MODE_THUMB
from unicorn.arm_const import UC_ARM_REG_LR, UC_ARM_REG_PC, UC_ARM_REG_R0, UC_ARM_REG_R1, UC_ARM_REG_SP

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
RET = 0x01000000
MAILBOX = 0x38000200
ROLES = {
    "CM7": ("cortex-m7", 0x08000000, 0x20000000, "ipc_product_server"),
    "CM4": ("cortex-m4", 0x08100000, 0x10000000, "ipc_product_client"),
}
STEPS = (
    ("CM4", 0, 0, "offline-rejects-request"),
    ("CM7", 0, 0, "cold-start"),
    ("CM7", 1, 100, "publish-first-snapshot"),
    ("CM4", 1, 100, "register-session"),
    ("CM7", 1, 200, "acknowledge-session"),
    ("CM4", 2, 200, "accept-command-and-reject-busy"),
    ("CM7", 2, 300, "dispatch-once"),
    ("CM4", 3, 300, "preserve-pending"),
    ("CM7", 3, 400, "finish-while-client-offline"),
    ("CM7", 4, 500, "reject-duplicate"),
    ("CM4", 4, 500, "publish-matched-error-and-state"),
    ("CM4", 5, 500, "reject-torn-and-stale-snapshots"),
    ("CM4", 6, 600, "queue-next-command"),
    ("CM4", 7, 12600, "timeout-without-resending"),
    ("CM7", 4, 12700, "accept-new-session-without-executing-old-request"),
    ("CM4", 8, 12700, "resynchronise-snapshot"),
)


def execute(argv, evidence):
    command = list(map(str, argv))
    process = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, errors="replace")
    evidence["commands"].append({
        "argv": command,
        "exit_code": process.returncode,
        "stdout": process.stdout,
        "stderr": process.stderr,
    })
    process.check_returncode()
    return process.stdout


def build(role, optimization, compiler, folder, evidence):
    cpu, rom, ram, endpoint = ROLES[role]
    folder.mkdir()
    common = ("Common/Inc", "Common/IPC/Inc", "Common/Media/Inc", "Common/Runtime/Inc")
    includes = (*common, f"{role}/Platform/IPC", f"{role}/Service/IPC")
    flags = [compiler, "--cpu", cpu, "--c99", f"-{optimization}", f"-DCORE_{role}"]
    for include in includes:
        flags.extend(("-I", ROOT / include))
    sources = (
        HERE / "ipc_product_pair.c",
        ROOT / "Common/IPC/Src/ipc_product.c",
        ROOT / "Common/IPC/Src/ipc_product_transport.c",
        ROOT / role / "Service/IPC" / f"{endpoint}.c",
    )
    objects = []
    for source in sources:
        obj = folder / (source.stem + ".o")
        evidence["sources"][source.relative_to(ROOT).as_posix()] = hashlib.sha256(source.read_bytes()).hexdigest()
        execute([*flags, "-c", source, "-o", obj], evidence)
        objects.append(obj)
    scatter = folder / "pair.sct"
    scatter.write_text(
        f"LR_ROM {rom:#010x} 0x00100000 {{\n"
        f"    ER_ROM {rom:#010x} 0x00100000 {{ .ANY (+RO) }}\n"
        f"    RW_MAILBOX {MAILBOX:#010x} UNINIT 0x00000A00 {{ *(.ipc_product) }}\n"
        f"    RW_RAM {ram:#010x} 0x00020000 {{ .ANY (+RW +ZI) }}\n"
        "}\n",
        encoding="ascii",
    )
    axf = folder / "pair.axf"
    execute([compiler.with_name("armlink.exe"), *objects, "--entry", "ProductPair_Run",
             "--scatter", scatter, "--map", "--list", folder / "pair.map", "-o", axf], evidence)
    return axf


def emulate(opt, images, evidence):
    emulator = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
    for address, size in ((RET, 0x1000), (0x38000000, 0x1000),
                          (0x08000000, 0x200000), (0x10000000, 0x20000), (0x20000000, 0x20000)):
        emulator.mem_map(address, size)
    entries = {}
    for role, image in images.items():
        with image.open("rb") as stream:
            elf = ELFFile(stream)
            location = elf.get_section_by_name(".symtab").get_symbol_by_name("g_ipc_product")[0]["st_value"]
            if location != MAILBOX:
                raise RuntimeError(f"{role} shared mailbox placed at {location:#x}")
            entries[role] = elf.header["e_entry"] | 1
            for section in elf.iter_sections():
                if section["sh_flags"] & 2 and section["sh_type"] == "SHT_PROGBITS" and section["sh_size"]:
                    emulator.mem_write(section["sh_addr"], section.data())
    for role, step, now, name in STEPS:
        emulator.reg_write(UC_ARM_REG_SP, ROLES[role][2] + 0x1FFF0)
        emulator.reg_write(UC_ARM_REG_LR, RET | 1)
        emulator.reg_write(UC_ARM_REG_R0, step)
        emulator.reg_write(UC_ARM_REG_R1, now)
        emulator.emu_start(entries[role], RET, count=1_000_000)
        failure_line = emulator.reg_read(UC_ARM_REG_R0)
        passed = emulator.reg_read(UC_ARM_REG_PC) == RET and failure_line == 0
        evidence["cases"].append({
            "optimization": opt, "role": role, "case": name,
            "result": "PASS" if passed else "FAIL", "failure_line": failure_line,
        })
        if not passed:
            raise RuntimeError(f"{opt} {role} {name} failed at line {failure_line}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--armcc", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True, help="new directory for commands and results")
    args = parser.parse_args()
    args.output.mkdir(parents=True)
    evidence = {"commands": [], "sources": {}, "cases": [], "hardware": "NOT_RUN"}
    try:
        evidence["compiler"] = execute([args.armcc, "--vsn"], evidence).strip()
        for opt in ("O0", "O2"):
            images = {role: build(role, opt, args.armcc, args.output / f"{role}_{opt}", evidence) for role in ROLES}
            emulate(opt, images, evidence)
    finally:
        (args.output / "results.json").write_text(json.dumps(evidence, indent=2) + "\n", encoding="utf-8")
    print(f"{len(evidence['cases'])} paired IPC steps passed")


if __name__ == "__main__":
    main()
