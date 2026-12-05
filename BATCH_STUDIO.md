# Batch Studio

Process complete protein–ligand PDB files or docking PDBQT poses and review the results in one editable HTML.

## Complete PDB complexes

```bash
panligra batch --input docking_complexes --output PanLigra_batch.html
```

## Docking PDBQT (single or multiple ligands)

```bash
panligra batch --receptor receptor.pdbqt --input poses --pose 1 --formal-charge 0 --output docking.html
```

The receptor may be PDB or PDBQT. The input can be a single ligand PDBQT file or a directory of PDBQT ligand files. Pose numbers are one-based in MODEL order; the default is 1. Vina scores are retained when reported. The same receptor and explicit charge are used for every ligand in directory mode, so only use a shared charge if it applies to every ligand. If omitted, formal charge is derived from a valid REMARK SMILES; otherwise that input fails with a clear diagnostic. Never use the partial charges in PDBQT as formal charges.

## Mixed and per-pose manifests

Paths are relative to the manifest. IDs must be unique, and each row supplies either a complete PDB path or a receptor/ligand pair. Use blank site for automatic detection of a single eligible PDB ligand or supply the precise PLIP site. Docked ligands are normalized to LIG:Z:900.

```csv
id,path,site,receptor,ligand,pose,formal_charge
crystal,structures/1abc.pdb,LIG:A:101,,,,
compound_1_pose_1,,,receptor.pdbqt,poses/compound_1.pdbqt,1,0
compound_1_pose_2,,,receptor.pdbqt,poses/compound_1.pdbqt,2,0
compound_2,,,receptor.pdb,poses/compound_2.pdbqt,1,-1
```

```bash
panligra batch --manifest complexes.csv --output PanLigra_batch.html
```

The Python API accepts the same dictionaries:

```python
from panligra import batch

batch([
    {"id": "crystal", "path": "complex.pdb", "site": "LIG:A:101"},
    {"id": "pose2", "receptor": "receptor.pdbqt", "ligand": "ligand.pdbqt",
     "pose": 2, "formal_charge": 0},
], "batch.html")
```

If running from source, use `python batch_studio.py` in place of `panligra batch`.

## Review and exports

Open the HTML in a desktop browser. Previous/Next captures the current layout; Save & Next marks an entry reviewed. Save editable HTML downloads a portable copy. The batch ZIP exports selected SVG, PNG, PDF (lossless raster), layout JSON and a failure/provenance report. Global style applies defaults while retaining per-object overrides. Original scientific scenes remain separate from edited layouts. Docking pose numbers, scores (when available), charge source and input SHA-256 hashes are retained in the batch report.

Default offline mode excludes external 3Dmol and PDF libraries; native 2D editing and figure export work without them. Use `--online` for network-dependent 3D functionality. Partial failures are recorded in a sidecar JSON and yield a nonzero exit code. Open Babel's executable must be available on PATH for PDBQT conversion. Validate the docking preparation/protonation state before interpreting PLIP interactions.
