"""Refresh only the six parent PDFs in the Year 1–6 and whole-school downloads."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from pathlib import Path
from subprocess import run
from urllib.parse import quote
from zipfile import ZipFile, ZIP_DEFLATED
import json

ROOT = Path(__file__).resolve().parent
manifest = json.loads((ROOT/'pack-sources.json').read_text())
handouts = manifest['handouts']
release = 'https://github.com/JPate-Hub/arithmetic-methods-downloads/releases/download/'
site = 'https://www.primarytoolkit.com/schooldownloads/handouts/'


def download(url, path, size):
    run(['curl', '--fail', '--silent', '--show-error', '--location', '--retry', '3',
         '--proto', '=https', '--max-time', '600', '--output', str(path), url], check=True)
    if path.stat().st_size != size:
        raise ValueError(f'Incorrect source size for {path}')


def update(source, destination, replacements):
    # Preserve the uncompressed contents and names of every other member.
    with ZipFile(source) as original, ZipFile(destination, 'w') as updated:
        infos = original.infolist()
        names = original.namelist()
        if len(names) != len(set(names)) or not set(replacements).issubset(names):
            raise ValueError('Missing or duplicate entries')
        expected = {info.filename:(info.file_size,info.CRC) for info in infos if info.filename not in replacements}
        for info in infos:
            if info.filename in replacements:
                name, pdf, old_hash = replacements[info.filename]
                if name in names or sha256(original.read(info)).hexdigest() != old_hash:
                    raise ValueError('Original handout changed or replacement already present')
                updated.writestr(name, pdf, compress_type=ZIP_DEFLATED)
            else:
                updated.writestr(info, original.read(info), compresslevel=1)
    with ZipFile(destination) as check:
        for name, pdf, _ in replacements.values():
            if check.read(name) != pdf:
                raise ValueError('Incorrect handout in ' + name)
        if len(check.infolist()) != len(infos) or check.testzip() is not None:
            raise ValueError('Invalid output archive')
        for name, properties in expected.items():
            info = check.getinfo(name)
            if properties != (info.file_size,info.CRC):
                raise ValueError(f'Changed file: {name}')


def get_pdf(item):
    name = item['file']
    path = Path('inputs')/name
    download(site+quote(name),path,item['bytes'])
    if sha256(path.read_bytes()).hexdigest() != item['sha256']:
        raise ValueError('Incorrect handout ' + name)
    return path.read_bytes()


def build(key):
    pack = manifest['packs'][key]
    source = Path('inputs')/pack['releaseFile']
    download(release+pack['releaseTag']+'/'+pack['releaseFile'],source,pack['bytes'])
    years = list(handouts) if key=='school' else [key[-1]]
    changes = {}
    for year in years:
        prefix = 'Year '+year+'/' if key=='school' else ''
        changes[prefix+'Year '+year+' - Parent Handout with QR codes.pdf'] = (
            prefix+handouts[year]['file'], pdfs[year], handouts[year]['previous'])
    target = Path('output')/pack['file'].replace(' ','.')
    update(source,target,changes)
    print(target.name, target.stat().st_size, flush=True)


if __name__ == '__main__':
    for folder in ['inputs','output']:
        Path(folder).mkdir()
    with ThreadPoolExecutor(max_workers=3) as pool:
        pdfs = dict(zip(handouts,pool.map(get_pdf,handouts.values())))
        list(pool.map(build,manifest['packs']))
