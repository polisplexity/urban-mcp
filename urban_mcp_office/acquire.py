"""Stage the exact upstream archive outside Git for a local Linux AMD64 build."""
import argparse
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

URL = "https://github.com/NatLabRockies/EnergyPlus/releases/download/v25.2.0/EnergyPlus-25.2.0-cf7368216c-Linux-Ubuntu22.04-x86_64.tar.gz"
SHA = "e454fecd0f40be2e7ad8b574722b58ef8b9adc15aadfa31716f1c70a93ced4da"
SIZE = 240239507
CACHE = Path(__file__).resolve().parents[1] / ".urban-mcp/energyplus-25.2.0"


def copy_checked(source, output):
    digest = sha256()
    total = 0
    with output.open("xb") as f:
        while chunk := source.read(1024 * 1024):
            total += len(chunk)
            if total > SIZE:
                raise ValueError("Archive too large")
            digest.update(chunk)
            f.write(chunk)
    if total != SIZE or digest.hexdigest() != SHA:
        raise ValueError("Archive size or SHA-256 mismatch")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--from-file", type=Path, help="Use an existing local release instead of downloading")
    args = parser.parse_args()
    CACHE.mkdir(exist_ok=True, parents=True)
    target = CACHE / "ep.tar.gz"
    if target.exists():
        with target.open("rb") as f:
            if target.stat().st_size != SIZE or sha256(f.read()).hexdigest() != SHA:
                raise ValueError("Unexpected cached file. Review it before proceeding")
        print("Verified cached release", SHA)
        return
    with TemporaryDirectory(dir=CACHE) as temp:
        path = Path(temp) / target.name
        source = args.from_file.open("rb") if args.from_file else urlopen(URL, timeout=120)
        with source:
            copy_checked(source, path)
        target.hardlink_to(path)
    print("Verified and staged release", SHA)


if __name__ == "__main__":
    main()
