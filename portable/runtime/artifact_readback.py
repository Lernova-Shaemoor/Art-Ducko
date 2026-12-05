"""Read a provider-issued link once, verify its bytes, then draw an accession mark.

The fresh HTTPS response is the only source of presentation bytes. Connector
observations enter on stdin; this process does not authenticate the caller or
observe the conversation UI. Never log the bearer URL.
"""
import argparse
import hashlib
import http.client
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile
from urllib import error, parse, request

from artifact_store import (artifact_id_check, filename_check, manifest_check,
                            provider_check, verify_retrieval)
from service_controls import stored_format, ServiceError, encoded, read, require, safe

BLOCK = 4 * 1024 * 1024
MAX_PREVIEW_PIXELS = 50_000_000


def trusted_link(url):
    require(isinstance(url, str), 'missing temporary Dropbox download URL')
    u = parse.urlsplit(url)
    host = u.hostname or ''
    require(u.scheme == 'https' and (host == 'dl.dropboxusercontent.com' or
            host.endswith('.dl.dropboxusercontent.com')) and u.port in (None, 443)
            and not u.username and not u.password and not u.fragment,
            'unrecognized Dropbox transport; cannot attest a fresh read-back')
    return url


class DropboxRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return super().redirect_request(req, fp, code, msg, headers, trusted_link(newurl))


def download(link, destination, expected_size, expected_digest):
    url = trusted_link(link.get('download_url'))
    opener = request.build_opener(DropboxRedirect())
    checksum, blocks = hashlib.sha256(), hashlib.sha256()
    size = block_size = 0
    block = hashlib.sha256()
    try:
        with opener.open(request.Request(url, headers={'Cache-Control': 'no-cache, no-store'}),
                         timeout=30) as response, destination.open('xb') as output:
            require(response.status == 200, 'download did not return original file bytes')
            while True:
                data = response.read(min(BLOCK - block_size, expected_size + 1 - size))
                if not data:
                    break
                size += len(data)
                require(size <= expected_size, 'download exceeds expected byte length')
                checksum.update(data)
                block.update(data)
                block_size += len(data)
                if block_size == BLOCK:
                    blocks.update(block.digest())
                    block, block_size = hashlib.sha256(), 0
                output.write(data)
    except error.HTTPError as exc:
        raise ServiceError(f'Dropbox download returned HTTP {exc.code}; request a fresh link') from None
    except (OSError, error.URLError, http.client.HTTPException) as exc:
        raise ServiceError('download unavailable or interrupted (' + type(exc).__name__ + ')') from None
    require(size == expected_size, 'download incomplete: byte length differs')
    require(checksum.hexdigest() == expected_digest, 'retrieved SHA-256 differs from source')
    if block_size:
        blocks.update(block.digest())
    if link.get('content_hash'):
        require(blocks.hexdigest() == link['content_hash'], 'Dropbox content hash differs')
    return {'size': size, 'sha256': checksum.hexdigest(), 'dropbox_hash_checked': bool(link.get('content_hash'))}


def draw_mark(original, marked, identity, provider_id, revision, media_type):
    from PIL import Image, ImageDraw, ImageOps
    view = None
    if media_type.startswith('image/'):
        try:
            opened = Image.open(original)
        except Image.DecompressionBombError as exc:
            raise ServiceError('image exceeds bounded preview size') from exc
        with opened as source:
            require(source.width * source.height <= MAX_PREVIEW_PIXELS, 'image exceeds bounded preview size')
            view = ImageOps.exif_transpose(source).convert('RGBA')
            view.thumbnail((1200, 1200))
    width = max(610, view.width if view is not None else 0)
    height = view.height if view is not None else 0
    stamp = Image.new('RGB', (width, height + 110), 'white')
    if view is not None:
        stamp.paste(view, ((width-view.width)//2, 0), view)
    draw = ImageDraw.Draw(stamp)
    draw.rectangle((0, height, width, height+110), fill='#e9eee7')
    draw.rectangle((0, height, width, height+3), fill='#294d43')
    for y, text in enumerate(['ARCHIVE ACCESSION  /  VERIFICATION COPY', 'Accession   '+identity,
                              'File ID     '+provider_id, 'SHA-256     '+revision]):
        draw.text((14, height+10+y*22), text, fill='#18362d')
    stamp.save(marked, format='PNG', compress_level=6)


def perform(source_path, messages, output_dir, *, archived=False, config_path=None):
    result = {'level':'attempted', 'displayed':False}
    directory = None
    original = None
    stage = 'source'
    try:
        source = read(source_path)
        if archived:
            manifest_check(source)
        identity, revision, size = source['artifact_id'], source['revision'], source['size']
        artifact_id_check(identity)
        filename_check(source['filename'])
        require(re.fullmatch(r'[a-f0-9]{64}', revision) and source['sha256'] == revision and
                type(size) is int and size >= 0, 'invalid original digest or size')
        result.update(artifact_id=identity, source_sha256=revision)
        stage = 'storage'
        account = messages.get('account_id')
        require(isinstance(account, str) and account.strip(), 'missing observed connected account')
        if archived:
            stored_id = source['payload']['id']
            require(source['payload']['account_id'] == account, 'wrong account for existing holding')
        else:
            require(config_path is not None, 'prepared transaction requires its selected archive config')
            config = read(config_path)
            require(stored_format(config.get('format'), 'artifact-store/1') and config.get('provider') == 'dropbox'
                    and config.get('account_id') == account, 'connected account differs from archive config')
            expected_path = config['root'] + '/artifacts/' + identity + '--' + revision + '--' + source['filename']
            require(source['payload_path'] == expected_path, 'transaction outside configured archive destination')
            uploaded = messages.get('upload') or {}
            require(uploaded.get('status') == 'completed', 'upload incomplete or failed; no confirmed file ID')
            entry = uploaded.get('file') or {}
            stored_id = entry.get('file_id')
            require(isinstance(stored_id, str) and re.fullmatch('id:[A-Za-z0-9_-]+', stored_id)
                    and entry.get('object_type') == 'file' and (entry.get('file') or {}).get('size',0) == size
                    and source['payload_path'].casefold() in
                    [str(entry.get(k,'')).casefold() for k in ('path','path_display')],
                    'upload acknowledgement does not identify the intended payload')
        result.update(level='stored', provider_id=stored_id)
        stage = 'metadata'
        metadata = messages.get('metadata') or {}
        file = metadata.get('file') or {}
        require(metadata.get('metadata_type') == 'file' and file.get('id') == stored_id,
                'stored file missing or stable ID lookup returned another object')
        observed = {'account_id':account, 'id':file['id'], 'rev':file.get('rev'),
                    'path':file.get('path_display'), 'size':file.get('size',0)}
        provider_check(observed, account, observed['path'], size)
        if archived:
            require(observed['rev'] == source['payload']['rev'], 'stored file revision changed')
        result.update(provider_rev=observed['rev'])
        stage = 'link'
        links = (messages.get('download') or {}).get('entries') or []
        require(len(links)==1 and links[0].get('id') == stored_id and links[0].get('size',0) == size,
                'fresh download link missing or belongs to another file')
        # A local file, caller-supplied bytes or a recycled output directory cannot satisfy this step.
        stage = 'download'
        directory = Path(tempfile.mkdtemp(prefix='readback-', dir=safe(output_dir).resolve()))
        original = directory / source['filename']
        measured = download(links[0], original, size, revision)
        if archived:
            verify_retrieval(source_path, original, observed)
        result.update(level='read-back verified', original=str(original), integrity=measured, provider=observed)
        stage = 'stamp'
        marked = directory / 'accession-mark.png'
        if marked == original:
            marked = directory / 'verification-copy.png'
        draw_mark(original, marked, identity, stored_id, revision, source['metadata']['media_type'])
        result.update(derivative=str(marked), derivative_sha256=hashlib.sha256(marked.read_bytes()).hexdigest())
        return result
    except (ValueError, KeyError, TypeError, OSError, ImportError) as exc:
        if directory and result['level'] != 'read-back verified':
            shutil.rmtree(directory)
        elif directory and stage == 'stamp' and 'marked' in locals():
            marked.unlink(missing_ok=True)
        # Transport errors are sanitized inside download; bearer-bearing URL parser failures are generic.
        result.update(incomplete_stage=stage, detail=str(exc) if isinstance(exc, ServiceError)
                      else f'{stage} failed ({type(exc).__name__})')
        return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    files = cli.add_mutually_exclusive_group(required=True)
    files.add_argument('--prepared', type=Path)
    files.add_argument('--manifest', type=Path)
    cli.add_argument('--config', type=Path, help='selected archive config for a prepared transaction')
    cli.add_argument('--output-dir', required=True, type=Path)
    args = cli.parse_args()
    result = perform(args.prepared or args.manifest, json.load(sys.stdin), args.output_dir,
                     archived=args.manifest is not None, config_path=args.config)
    print(encoded(result).decode())
    return 2 if 'incomplete_stage' in result else 0


if __name__ == '__main__':
    sys.exit(main())
