"""Shared PDBQT preparation for the GUI and Batch Studio."""
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

def _find_obabel():
    for name in ("obabel", "obabel.exe"):
        path = shutil.which(name)
        if path:
            return path
    return None

def _pdbqt_pose_formal_charge(path, pose_index=0):
    """Read total *formal* charge only from an explicitly provided PDBQT SMILES remark.

    PDBQT ATOM charges are fractional force-field charges, not atom formal charges.
    Missing or invalid SMILES must never be silently interpreted as charge zero.
    """
    blocks = _extract_pdbqt_models(path)
    if not 0 <= pose_index < len(blocks):
        return None
    match = re.search(r"^REMARK\s+SMILES\s+([^\r\n]+)", blocks[pose_index], re.M | re.I)
    if not match:
        return None
    from rdkit import Chem
    molecule = Chem.MolFromSmiles(match.group(1).strip())
    return int(Chem.GetFormalCharge(molecule)) if molecule is not None else None


def _extract_pdbqt_models(path):
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    blocks = re.findall(r"^MODEL[ \t]+\d+[^\n]*\n.*?^ENDMDL[ \t]*$", text, flags=re.S|re.M|re.I)
    if blocks:
        if len(blocks) != len(re.findall(r"^MODEL[ \t]+\d+", text, flags=re.M|re.I)):
            raise ValueError("Incomplete PDBQT MODEL/ENDMDL records.")
        # Meeko may write a shared SMILES remark before the first MODEL.
        prefix = text.split(blocks[0], 1)[0]
        remarks = "\n".join(line for line in prefix.splitlines() if re.match(r"^REMARK\s+SMILES\s+", line, re.I))
        return [(remarks + "\n" + block) if remarks and not re.search(r"^REMARK\s+SMILES\s+", block, re.M | re.I) else block for block in blocks]
    if re.search(r"^\s*MODEL\b", text, flags=re.M|re.I):
        raise ValueError("Incomplete PDBQT MODEL/ENDMDL records.")
    return [text]

def _safe_remove(path, attempts=20, delay=0.20):
    """Best-effort Windows-safe removal of a temporary file.

    Antivirus/indexer/Open Babel child processes can briefly retain a handle
    even after subprocess.run() returns. Cleanup must never convert a
    successful PDBQT conversion into a fatal WinError 32.
    """
    if path is None:
        return
    target = Path(path)
    for _ in range(max(1, attempts)):
        try:
            target.unlink(missing_ok=True)
            return
        except PermissionError:
            import time
            time.sleep(delay)
        except OSError:
            import time
            time.sleep(delay)
    # Leave the file in place rather than failing the scientific workflow.

def _convert_with_obabel(input_path, output_path, input_format, selected_block=None):
    obabel = _find_obabel()
    if not obabel:
        raise RuntimeError("Open Babel executable 'obabel' was not found. Install openbabel-wheel in the PanLigra environment.")
    source = Path(input_path)
    cleanup = None
    if selected_block is not None:
        # Create, close, and then write the selected pose so no Python handle
        # remains open while Open Babel reads the file on Windows.
        temp = tempfile.NamedTemporaryFile(
            mode="w", prefix="panligra_pose_", suffix="." + input_format,
            encoding="utf-8", newline="", delete=False
        )
        try:
            temp.write(selected_block + "\n")
            temp.flush()
        finally:
            temp.close()
        cleanup = Path(temp.name)
        source = cleanup
    try:
        cmd = [obabel, "-i", input_format, str(source), "-o", "pdb", "-O", str(output_path)]
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if result.returncode != 0 or not Path(output_path).exists():
            msg = (result.stderr or result.stdout or "Open Babel conversion failed.").strip()
            raise RuntimeError(msg)
    finally:
        # Cleanup failure must not mask a successful Open Babel conversion.
        _safe_remove(cleanup)

def _normalize_docked_ligand_pdb(pdb_path, out_path, chain="Z", residue_number=900, residue_name="LIG", start_serial=1):
    """Normalize a converted docking pose into a PLIP-friendly ligand residue.

    Atom serials are rewritten consistently and any CONECT records emitted by Open Babel
    are remapped to the new serials and placed before END, preserving ligand connectivity.
    """
    lines = Path(pdb_path).read_text(encoding="utf-8", errors="replace").splitlines()
    atom_lines=[]; conect=[]; serial_map={}
    serial=max(1, int(start_serial))
    for line in lines:
        if line.startswith(("ATOM", "HETATM")):
            if serial > 99999:
                raise ValueError("Combined structure exceeds the PDB atom serial limit (99999).")
            s=line.ljust(80)
            record="HETATM"
            atom_name=s[12:16]
            element=s[76:78].strip()
            if not element:
                raw = re.sub(r"[^A-Za-z]", "", atom_name).strip()
                element = raw[:2].title() if raw[:2].lower() in {"cl","br"} else raw[:1].upper()
            x=s[30:38]; y=s[38:46]; z=s[46:54]
            charge=s[78:80] if len(s)>=80 else "  "
            old_serial = s[6:11].strip()
            if old_serial.isdigit():
                serial_map[int(old_serial)] = serial
            new=(f"{record:<6}{serial:5d} {atom_name:>4} {residue_name:>3} {chain:1}{residue_number:4d}    "
                 f"{x:>8}{y:>8}{z:>8}  1.00  0.00          {element:>2}{charge:>2}")
            atom_lines.append(new)
            serial+=1
        elif line.startswith("CONECT"):
            fields=[line[i:i+5].strip() for i in range(6, len(line), 5)]
            nums=[]
            for token in fields:
                try:
                    nums.append(serial_map.get(int(token)))
                except ValueError:
                    nums.append(None)
            nums=[n for n in nums if n is not None]
            if len(nums)>=2:
                conect.append("CONECT" + "".join(f"{n:5d}" for n in nums))
    if not atom_lines:
        raise RuntimeError("The selected PDBQT pose did not contain any atom records after conversion.")
    Path(out_path).write_text("\n".join(atom_lines + conect + ["TER", "END"]) + "\n", encoding="utf-8")

def _validate_pdb_has_atoms(path, role):
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    if not any(line.startswith(("ATOM", "HETATM")) for line in lines):
        raise RuntimeError(f"The uploaded {role} does not contain any ATOM/HETATM records.")

def _build_pdbqt_complex(receptor_path, ligand_path, work_root, pose_index=0):
    work_root = Path(work_root)
    if Path(receptor_path).suffix.lower() not in {".pdb", ".pdbqt"}:
        raise ValueError("Receptor must be PDB or PDBQT.")
    if Path(ligand_path).suffix.lower() != ".pdbqt":
        raise ValueError("Docking ligand must be PDBQT.")
    receptor_pdb = work_root / "receptor.pdb"
    ligand_pdb_raw = work_root / "ligand_raw.pdb"
    ligand_pdb = work_root / "ligand_normalized.pdb"

    receptor_suffix = Path(receptor_path).suffix.lower()
    if receptor_suffix == ".pdbqt":
        _convert_with_obabel(receptor_path, receptor_pdb, "pdbqt")
    else:
        receptor_pdb.write_bytes(Path(receptor_path).read_bytes())
    _validate_pdb_has_atoms(receptor_pdb, "protein / receptor")

    blocks = _extract_pdbqt_models(ligand_path)
    if pose_index < 0 or pose_index >= len(blocks):
        raise ValueError(f"Docking pose {pose_index + 1} is outside the available range (1–{len(blocks)}).")
    _convert_with_obabel(ligand_path, ligand_pdb_raw, "pdbqt", selected_block=blocks[pose_index])
    _validate_pdb_has_atoms(ligand_pdb_raw, "ligand / docking pose")

    receptor_serials=[]
    for line in receptor_pdb.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith(("ATOM", "HETATM")):
            try:
                receptor_serials.append(int(line[6:11]))
            except ValueError:
                pass
    ligand_start=(max(receptor_serials)+1) if receptor_serials else 1
    receptor_atoms = receptor_pdb.read_text(encoding="utf-8", errors="replace").splitlines()
    if any(x.startswith(("ATOM", "HETATM")) and x[21:26].strip() == "Z 900" for x in receptor_atoms):
        raise ValueError("Receptor already contains residue Z:900; rename that residue before docking import.")
    _normalize_docked_ligand_pdb(
        ligand_pdb_raw,
        ligand_pdb,
        start_serial=ligand_start,
    )

    combined = work_root / "panligra_pdbqt_complex.pdb"
    receptor_lines=[x for x in receptor_pdb.read_text(encoding="utf-8", errors="replace").splitlines() if x[:6].strip() in {"ATOM", "HETATM", "TER"}]
    ligand_lines=[x for x in ligand_pdb.read_text(encoding="utf-8", errors="replace").splitlines() if x[:6].strip() in {"ATOM", "HETATM", "TER"}]
    ligand_conect = [x for x in ligand_pdb.read_text(encoding="utf-8").splitlines() if x.startswith("CONECT")]
    receptor_conect = [x for x in receptor_atoms if x.startswith("CONECT")]
    combined.write_text("\n".join(receptor_lines + ["TER"] + ligand_lines + receptor_conect + ligand_conect + ["END"]) + "\n", encoding="utf-8")
    return combined, len(blocks)

def _pose_scores(path):
    """Return Vina REMARK scores in MODEL order when available."""
    blocks = _extract_pdbqt_models(path)
    scores = []
    for block in blocks:
        score = None
        for line in block.splitlines():
            m = re.search(r"REMARK\s+VINA\s+RESULT:\s+(-?\d+(?:\.\d+)?)", line, flags=re.I)
            if m:
                try:
                    score = float(m.group(1))
                except ValueError:
                    pass
                break
        scores.append(score)
    return scores


