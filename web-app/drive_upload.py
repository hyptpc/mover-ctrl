import base64
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

_config_dir = Path.home() / '.config' / 'mover-ctrl'
_executor = ThreadPoolExecutor(max_workers=1)
_jobs = {}
_jobs_lock = threading.Lock()


def _upload(label, filename, image):
    settings = json.loads((_config_dir / 'drive-upload.json').read_text())
    url = settings['url']
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme != 'https' or parsed.hostname != 'script.google.com' or not parsed.path.endswith('/exec'):
        raise RuntimeError('Invalid Drive upload URL.')
    key = (_config_dir / 'drive-upload-key').read_text().strip()
    if not key:
        raise RuntimeError('Drive upload key is empty.')
    proxy = settings.get('proxy')
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({'http': proxy, 'https': proxy} if proxy else {}))
    body = json.dumps({
        'key': key, 'label': label, 'filename': filename,
        'image': base64.b64encode(image).decode('ascii'),
    }).encode('utf-8')
    for attempt in range(3):
        request = urllib.request.Request(url, data=body, headers={'Content-Type': 'application/json'})
        try:
            with opener.open(request, timeout=10) as response:
                result = json.loads(response.read(65536))
            if not isinstance(result, dict) or result.get('ok') is not True or not result.get('fileId'):
                error = result.get('error', 'invalid_response') if isinstance(result, dict) else 'invalid_response'
                if error not in ('unauthorized', 'invalid_request', 'invalid_image', 'upload_failed'):
                    error = 'invalid_response'
                raise RuntimeError('Drive upload failed: ' + error)
            return 'Drive: saved to ' + label
        except (urllib.error.URLError, OSError):
            if attempt == 2:
                raise RuntimeError('Drive upload failed: connection error.') from None
            time.sleep(attempt + 1)
        except (ValueError, TypeError):
            raise RuntimeError('Drive upload failed: invalid response.') from None


def enqueue_snapshot(label, filename, image):
    label = label.strip()
    if not label or len(label) > 128:
        raise ValueError('Drive label must be 1–128 characters.')
    if len(image) > 6000000:
        raise ValueError('Image is too large for Drive upload.')
    with _jobs_lock:
        if sum(not future.done() for future in _jobs.values()) >= 8:
            raise RuntimeError('Drive queue is full. Try again later.')
        if len(_jobs) >= 100:
            for old_id in list(_jobs):
                if _jobs[old_id].done():
                    del _jobs[old_id]
                    if len(_jobs) < 100:
                        break
        job_id = uuid.uuid4().hex
        _jobs[job_id] = _executor.submit(_upload, label, filename, image)
    return job_id


def upload_status(job_id):
    with _jobs_lock:
        future = _jobs.get(job_id)
    if future is None:
        return 'Drive upload status is unavailable.', True
    if not future.done():
        return 'Drive: uploading…', False
    try:
        return future.result(), True
    except (RuntimeError, ValueError) as error:
        return str(error), True
    except Exception:
        return 'Drive upload failed. Check upload configuration.', True
