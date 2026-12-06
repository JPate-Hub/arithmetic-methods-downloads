import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zipfile import ZIP_STORED, ZipFile, ZipInfo


REPO = 'JPate-Hub/arithmetic-methods-downloads'
BASE_TAG = 'v6-final-mental-maths-guides'
PACK_TAG = 'v7-parent-handouts-in-packs'
SOURCE = f'https://github.com/{REPO}/releases/download/{BASE_TAG}/'
ZIPS = json.loads(r'''[{"key":"year-1","name":"Year.1.Arithmetic.Methods.zip","bytes":21411285,"count":326,"sha256":"c3a248e000b6811f3f3b0a650fdcb10e265ec4b193c839378622c4ea78c91f1f"},{"key":"year-2","name":"Year.2.Arithmetic.Methods.zip","bytes":114693829,"count":837,"sha256":"8a5b367f719d17a0737e54562cc8298a80df7444e3edeb4434d322de2564f974"},{"key":"year-3","name":"Year.3.Arithmetic.Methods.zip","bytes":98032896,"count":831,"sha256":"5b6ee7c9f654e4f9498d9d94651eee3fee70ac6b498fd787b410b700e59c2e81"},{"key":"year-4","name":"Year.4.Arithmetic.Methods.zip","bytes":111002649,"count":1037,"sha256":"d0ecf851d26d3bfb29992d8a6690c440391e8555ef34cb4e2629845859108586"},{"key":"year-5","name":"Year.5.Arithmetic.Methods.zip","bytes":172777095,"count":1533,"sha256":"d7169ea0b13147693bdf3a2c8f295e4e14c7b74eeaac50c4eef434d87f1a02c3"},{"key":"year-6","name":"Year.6.Arithmetic.Methods.zip","bytes":301666092,"count":2401,"sha256":"891d4ae95d942a49268126b80024e151ebb67be2004056fffab76baa1c7f530d"},{"key":"school","name":"Arithmetic.Methods.School.Pack.zip","bytes":819681246,"count":6965,"sha256":"98fcfa72e2158c2b1f86d47d00585f0b54a65cf0d35936e89e59032597fd0862"}]''')
HANDOUTS = json.loads(r'''[{"year":1,"name":"Year-1-Arithmetic-at-Home-Videos-and-Printouts.pdf","bytes":1225606,"sha256":"76082c2569129c57244b686af36ef20ecfe3e14cb47133b287f7d6f05f41beb1"},{"year":2,"name":"Year-2-Arithmetic-at-Home-Videos-and-Printouts.pdf","bytes":3934203,"sha256":"9acc1fe95741ac7fb8314718409e0e5837159de8f4c6b8b12c67c3ee8bd1e5c7"},{"year":3,"name":"Year-3-Arithmetic-at-Home-Videos-and-Printouts.pdf","bytes":3024433,"sha256":"647a710242dab296a2b179d4367a27ea9f93e4411cbfe530e3ff2d44186c9283"},{"year":4,"name":"Year-4-Arithmetic-at-Home-Videos-and-Printouts.pdf","bytes":3176150,"sha256":"0f0ba3cd5e9cefaf494f7e764af29d9d8cb18471ca70bbd981c79cb4baf2d1b2"},{"year":5,"name":"Year-5-Arithmetic-at-Home-Videos-and-Printouts.pdf","bytes":5693064,"sha256":"17da5c9e922757e515a8968b501aec45fae2f51aedf3afa6df96b01dae85ffe2"},{"year":6,"name":"Year-6-Arithmetic-at-Home-Videos-and-Printouts.pdf","bytes":10348084,"sha256":"f1e88df859efbcc432545f003a62370742a06177292a356b3d52fdb8ea250905"}]''')
DIST = Path('updated-packs')


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def download(item, destination):
    url = SOURCE + item['name']
    for attempt in range(3):
        digest = hashlib.sha256()
        try:
            with urlopen(Request(url, headers={'User-Agent': 'Primary-Toolkit-Packager'}), timeout=80) as response:
                with destination.open('wb') as stream:
                    while data := response.read(1024 * 1024):
                        stream.write(data)
                        digest.update(data)
            assert destination.stat().st_size == item['bytes'], item['name']
            assert digest.hexdigest() == item['sha256'], item['name']
            return
        except (HTTPError, URLError, OSError) as error:
            if attempt == 2:
                raise
            print(f'Retrying {item["name"]}: {error}', flush=True)
            time.sleep(3 * (attempt + 1))


def add_handouts(pack, archive, papers):
    def fingerprint(info):
        return info.filename, info.CRC, info.file_size, info.compress_size, info.compress_type, info.date_time

    with ZipFile(archive, 'a') as bundle:
        before = [fingerprint(info) for info in bundle.infolist()]
        names = {item[0].casefold() for item in before}
        total = sum(not info.is_dir() for info in bundle.infolist())
        assert total == pack['count'], (pack['key'], total, pack['count'])
        additions = {}
        years = range(1, 7) if pack['key'] == 'school' else [int(pack['key'].split('-')[1])]
        for year in years:
            prefix = f'Year {year}/' if pack['key'] == 'school' else ''
            if prefix:
                assert any(info.filename.startswith(prefix) and not info.is_dir() for info in bundle.infolist()), prefix
            filename = f'{prefix}Year {year} - Parent Handout with QR codes.pdf'
            assert filename.casefold() not in names, filename
            info = ZipInfo(filename, (2026, 12, 6, 0, 0, 0))
            info.compress_type = ZIP_STORED
            info.external_attr = 0o100644 << 16
            data = papers[year].read_bytes()
            bundle.writestr(info, data)
            additions[filename] = hashlib.sha256(data).hexdigest()

    with ZipFile(archive) as result:
        entries = result.infolist()
        assert len(entries) == len(before) + len(additions), archive
        assert [fingerprint(info) for info in entries[:len(before)]] == before, archive
        for name, digest in additions.items():
            assert hashlib.sha256(result.read(name)).hexdigest() == digest, name
    return {'key': pack['key'], 'name': archive.name, 'bytes': archive.stat().st_size,
            'count': pack['count'] + len(additions), 'sha256': sha256(archive)}


def gh(*args):
    return subprocess.check_output(['gh', *args], text=True).strip()


def publish(built):
    releases_path = f'repos/{REPO}/releases'
    title = 'Arithmetic Methods packs with parent handouts'
    releases = json.loads(gh('api', f'{releases_path}?per_page=100'))
    candidates = [item for item in releases if item['tag_name'] == PACK_TAG
                  or (item['draft'] and item['name'] == title)]
    assert len(candidates) <= 1, 'Multiple candidate releases found'
    if candidates:
        release = candidates[0]
    else:
        release = json.loads(gh(
            'api', '--method', 'POST', releases_path, '-f', f'tag_name={PACK_TAG}',
            '-f', 'target_commitish=main', '-F', 'draft=true',
            '-f', f'name={title}', '-f', 'make_latest=false',
            '-f', 'body=Whole-school and Years 1–6 packs including the Parent Handouts with QR codes.',
        ))
    upload_url = release['upload_url'].split('{', 1)[0]
    release_path = f'{releases_path}/{release["id"]}'
    assert upload_url == f'https://uploads.github.com/{release_path}/assets'
    endpoint = f'{release_path}/assets?per_page=100'
    assets = {item['name']: item for item in json.loads(gh('api', endpoint))}
    expected = {item['name'] for item in built}
    assert set(assets) <= expected, 'Unexpected assets in the release'
    for pack in built:
        name = pack['name']
        if name not in assets:
            assert release['draft'], 'Published release is missing an archive'
            with (DIST / name).open('rb') as archive:
                query = urlencode({'name': name})
                request = Request(f'{upload_url}?{query}', data=archive, method='POST', headers={
                    'Authorization': f'Bearer {os.environ["GH_TOKEN"]}',
                    'Content-Type': 'application/zip',
                    'Content-Length': str(pack['bytes']),
                    'Accept': 'application/vnd.github+json',
                    'User-Agent': 'Primary-Toolkit-Packager',
                })
                with urlopen(request, timeout=210) as response:
                    assert response.status == 201, name
                    assets[name] = json.load(response)
        asset = assets[name]
        assert asset['state'] == 'uploaded' and asset['size'] == pack['bytes'], name
        assert asset['digest'] == f'sha256:{pack["sha256"]}', name
        print(f'Verified release asset {name}', flush=True)

    if release['draft']:
        published = json.loads(gh('api', '--method', 'PATCH', release_path, '-F', 'draft=false',
                                  '-f', 'make_latest=false'))
        assert published['tag_name'] == PACK_TAG and not published['draft']
    for attempt in range(4):
        try:
            for pack in built:
                url = f'https://github.com/{REPO}/releases/download/{PACK_TAG}/{pack["name"]}'
                with urlopen(Request(url, method='HEAD'), timeout=45) as response:
                    assert int(response.headers['Content-Length']) == pack['bytes'], pack['name']
            break
        except (HTTPError, URLError):
            if attempt == 3:
                raise
            time.sleep(4 * (attempt + 1))
    print('PACK_MANIFEST=' + json.dumps(built, separators=(',', ':')), flush=True)


def main():
    DIST.mkdir(exist_ok=True)
    papers = {}
    for paper in HANDOUTS:
        path = DIST / paper['name']
        download(paper, path)
        papers[paper['year']] = path
    built = []
    for pack in ZIPS:
        archive = DIST / pack['name']
        download(pack, archive)
        result = add_handouts(pack, archive, papers)
        built.append(result)
        print(f'Verified {result["name"]} with {result["count"]} files', flush=True)
    publish(built)


if __name__ == '__main__':
    main()
