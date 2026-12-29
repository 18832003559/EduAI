from pathlib import Path
from zipfile import ZipFile, ZIP_DEFLATED
import json
ROOT=Path(__file__).resolve().parent
def build():
    files=["SKILL.md","workflow.json","contract.md","registry.md","scene.md",
           "patterns.md","patterns.json","subjects/junior.md","subjects/senior.md",
           "subjects/physics.md","variants/SKILL.md","solver/SKILL.md","analysis/SKILL.md"]
    files += [f"{i:02}/SKILL.md" for i in range(1,11)]
    with ZipFile(ROOT/"eduai-physics-v04.zip","w",ZIP_DEFLATED) as package:
        for name in files:
            package.write(ROOT/name,name)
    with ZipFile(ROOT/"eduai-v04-offline.zip","w",ZIP_DEFLATED) as z:
        for file in sorted(ROOT.rglob("*")):
            if file.is_file() and file.suffix in {".md",".json",".png",".py"}:
                z.write(file, file.relative_to(ROOT).as_posix())
if __name__=="__main__":
    build()
