"""Gera build/version_info.txt (metadados do .exe exibidos em Propriedades)."""
import re
import sys
from pathlib import Path

version = sys.argv[1]
nums = [int(x) for x in re.findall(r"\d+", version)[:4]]
nums += [0] * (4 - len(nums))
t = tuple(nums)
out = Path(__file__).resolve().parent.parent.parent / "build" / "version_info.txt"
out.parent.mkdir(exist_ok=True)
out.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={t}, prodvers={t}),
  kids=[
    StringFileInfo([StringTable('041604B0', [
      StringStruct('CompanyName', 'VelaSmart'),
      StringStruct('FileDescription', 'Prisma RGB'),
      StringStruct('FileVersion', '{version}'),
      StringStruct('InternalName', 'PrismaRGB'),
      StringStruct('OriginalFilename', 'PrismaRGB.exe'),
      StringStruct('ProductName', 'Prisma RGB'),
      StringStruct('ProductVersion', '{version}')])]),
    VarFileInfo([VarStruct('Translation', [0x0416, 1200])])
  ]
)
""", encoding="utf-8")
print(out)
