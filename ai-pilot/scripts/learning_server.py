import json
import os
import pathlib
import re
import secrets
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from learning_contract import TEMPLATES
from link_fetch import fetch_link
from learning_workflow import LearningWorkflow
from provider_catalog import list_providers
from supabase_store import choose_version_repo
from ai_adapter import ConfigError
from supabase_store import SupabaseConfigError, SupabaseError

ROOT = pathlib.Path(__file__).resolve().parents[1]
MAX_BODY = 65536
POST_ROUTES = {'/api/preview', '/api/cancel', '/api/confirm', '/api/edit', '/api/review',
               '/api/rollback', '/api/history', '/api/versions', '/api/version-provenance', '/api/link'}


def _configured_supabase_url():
    configured = (os.environ.get('LWB_SUPABASE_URL') or '').strip()
    if configured:
        return configured
    path = ROOT / 'ui' / 'assets' / 'supabase-config.js'
    try:
        match = re.search(r'"url"\s*:\s*"(https?://[^"]+)"', path.read_text(encoding='utf-8'))
        return match.group(1) if match else ''
    except OSError:
        return ''


def build_csp():
    connect = ["'self'"]
    base = _configured_supabase_url().rstrip('/')
    if base:
        connect.append(base)
        host = urllib.parse.urlsplit(base).hostname or ''
        if host.endswith('.supabase.co'):
            connect.append('https://' + host[:-len('.supabase.co')] + '.functions.supabase.co')
    return ("default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "connect-src " + ' '.join(dict.fromkeys(connect)) +
            "; img-src 'self' data:; frame-src 'self' data:; frame-ancestors 'none'; "
            "worker-src 'self' blob:; base-uri 'none'; form-action 'self'")


CSP = build_csp()
PAGES = {'/assistant-demo.html', '/workbench-demo.html', '/versions-demo.html', '/login.html',
         '/library.html', '/quiz.html', '/wrongbook.html', '/review.html', '/search.html', '/settings.html', '/set-key.html',
         '/sandbox.html'}
ASSETS = {
    '/assets/app.css': 'text/css; charset=utf-8',
    '/assets/shell.css': 'text/css; charset=utf-8',
    '/assets/data.js': 'application/javascript; charset=utf-8',
    '/assets/store.js': 'application/javascript; charset=utf-8',
    '/assets/cloud.js': 'application/javascript; charset=utf-8',
    '/assets/sync.js': 'application/javascript; charset=utf-8',
    '/assets/theme.js': 'application/javascript; charset=utf-8',
    '/assets/nav.js': 'application/javascript; charset=utf-8',
    '/assets/workbench.js': 'application/javascript; charset=utf-8',
    '/assets/library.js': 'application/javascript; charset=utf-8',
    '/assets/quiz.js': 'application/javascript; charset=utf-8',
    '/assets/wrongbook.js': 'application/javascript; charset=utf-8',
    '/assets/review.js': 'application/javascript; charset=utf-8',
    '/assets/search.js': 'application/javascript; charset=utf-8',
    '/assets/versions.js': 'application/javascript; charset=utf-8',
    '/assets/bridge.js': 'application/javascript; charset=utf-8',
    '/assets/assistant.js': 'application/javascript; charset=utf-8',
    '/assets/prompts.js': 'application/javascript; charset=utf-8',
    '/assets/render.js': 'application/javascript; charset=utf-8',
    '/assets/auth.js': 'application/javascript; charset=utf-8',
    '/assets/login.js': 'application/javascript; charset=utf-8',
    '/assets/set-key.js': 'application/javascript; charset=utf-8',
    '/assets/supabase-config.js': 'application/javascript; charset=utf-8',
    '/assets/settings.js': 'application/javascript; charset=utf-8',
    '/assets/model.js': 'application/javascript; charset=utf-8',
    '/assets/links.js': 'application/javascript; charset=utf-8',
    '/assets/intake.js': 'application/javascript; charset=utf-8',
    '/vendor/pdf/pdf.min.js': 'application/javascript; charset=utf-8',
    '/vendor/pdf/pdf.worker.min.js': 'application/javascript; charset=utf-8',
}


def load_sample():
    return json.loads((ROOT.parent / 'C-sample-input.json').read_text(encoding='utf-8'))


class BoundedThreadingHTTPServer(ThreadingHTTPServer):
    """限制并发处理线程数，避免慢连接耗尽线程；排满时直接关闭新连接。"""
    daemon_threads = True
    request_queue_size = 16
    max_workers = 32

    def __init__(self, *args, **kwargs):
        self._slots = threading.BoundedSemaphore(self.max_workers)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            self.close_request(request)
            return
        super().process_request(request, client_address)

    def shutdown_request(self, request):
        try:
            super().shutdown_request(request)
        finally:
            try:
                self._slots.release()
            except ValueError:
                pass

def create_server(database_path=None, host='127.0.0.1', port=8765):
    if host != '127.0.0.1':
        raise ValueError('loopback_only')
    workflow = LearningWorkflow(database_path or ROOT / 'learning.db')
    versions = choose_version_repo(os.environ, sqlite_factory=lambda: workflow.store)
    csrf = secrets.token_urlsafe(32)
    class Handler(BaseHTTPRequestHandler):
        timeout = 10
        def finish(self):
            try:
                super().finish()
            finally:
                if getattr(self.server, '_closing', False):
                    workflow.close()
        def log_message(self, fmt, *args):
            return
        def headers_out(self, status, typ='application/json; charset=utf-8'):
            self.send_response(status)
            self.send_header('Content-Type', typ)
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('Content-Security-Policy', CSP)
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
        def send_json(self, status, value):
            self.headers_out(status)
            self.wfile.write(json.dumps(value, ensure_ascii=False).encode())
        def cookies(self):
            jar = {}
            for part in (self.headers.get('Cookie') or '').split(';'):
                if '=' in part:
                    key, value = part.split('=', 1)
                    jar[key.strip()] = value.strip()
            return jar
        def guard(self, post=False):
            if self.client_address[0] != '127.0.0.1' or self.headers.get('Host') != f'127.0.0.1:{self.server.server_port}':
                self.send_json(403, {'error':'forbidden'}); return False
            expected_origin = f'http://127.0.0.1:{self.server.server_port}'
            if not post and self.headers.get('Origin') not in (None, expected_origin):
                self.send_json(403, {'error':'forbidden'}); return False
            if post and self.headers.get('Origin') != expected_origin:
                self.send_json(403, {'error':'forbidden'}); return False
            if post and (self.headers.get('X-CSRF-Token') != csrf or self.cookies().get('csrf') != csrf):
                self.send_json(403, {'error':'forbidden'}); return False
            return True
        def storage_error(self, exc):
            return (exc.__class__.__module__ == 'sqlite3' or isinstance(exc, SupabaseError)
                    or exc.__class__.__name__ == 'SupabaseError')
        def do_GET(self):
            if not self.guard(): return
            route = self.path.split('?', 1)[0]
            try:
                if route == '/api/version-provenance':
                    from urllib.parse import parse_qs
                    query = parse_qs(self.path.partition('?')[2])
                    values = query.get('version_id', [])
                    if len(values) != 1 or not values[0].isdigit():
                        self.send_json(400, {'error':'invalid_request'}); return
                    self.send_json(200, {'items': versions.list_version_provenance(int(values[0]))})
                    return
                if route == '/':
                    self.send_response(200)
                    self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('X-Content-Type-Options', 'nosniff')
                    self.send_header('Content-Security-Policy', CSP)
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Set-Cookie', f'csrf={csrf}; SameSite=Strict; Path=/')
                    self.end_headers()
                    self.wfile.write((ROOT/'ui'/'index.html').read_bytes())
                elif route in PAGES or route in ASSETS:
                    relative = route.lstrip('/')
                    target = ROOT / 'ui' / relative
                    content_type = ASSETS.get(route, 'text/html; charset=utf-8')
                    self.send_response(200)
                    self.send_header('Content-Type', content_type)
                    self.send_header('X-Content-Type-Options', 'nosniff')
                    self.send_header('Content-Security-Policy', CSP)
                    self.send_header('Cache-Control', 'no-store')
                    self.end_headers()
                    if target.exists():
                        self.wfile.write(target.read_bytes())
                    elif route == '/assets/supabase-config.js':
                        # 未生成运行时配置时返回空配置，避免 404 破坏页面
                        self.wfile.write(b"window.WB_SUPABASE_CONFIG={url:'',anonKey:'',env:'unset'};\n")
                    else:
                        self.wfile.write(b'')
                elif route == '/api/session':
                    self.send_response(200)
                    self.send_header('Content-Type', 'application/json; charset=utf-8')
                    self.send_header('X-Content-Type-Options', 'nosniff')
                    self.send_header('Content-Security-Policy', CSP)
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Set-Cookie', f'csrf={csrf}; HttpOnly; SameSite=Strict; Path=/')
                    self.end_headers()
                    self.wfile.write(json.dumps({'csrf':csrf}).encode())
                elif route == '/api/sample': self.send_json(200, load_sample())
                elif route == '/api/templates': self.send_json(200, TEMPLATES)
                elif route == '/api/providers': self.send_json(200, list_providers())
                elif route == '/api/versions': self.send_json(200, {'items': versions.list_versions()})
                else: self.send_json(404, {'error':'not_found'})
            except SupabaseConfigError as exc:
                self.send_json(503, {'error': exc.code})
            except Exception as exc:
                if self.storage_error(exc):
                    self.send_json(502, {'error':'storage_error'})
                else:
                    self.send_json(500, {'error':'internal_error'})
        def do_POST(self):
            length = self.headers.get('Content-Length','')
            if not length.isdigit():
                self.close_connection = True
                self.send_json(411, {'error':'length_required'}); return
            declared = int(length)
            route = self.path.split('?', 1)[0]
            if declared > MAX_BODY:
                self.close_connection = True
                self.send_json(413, {'error':'body_too_large'}); return
            if not self.guard(True):
                self.close_connection = True
                return
            if route not in POST_ROUTES:
                self.close_connection = True
                self.send_json(404, {'error':'not_found'}); return
            if self.headers.get_content_type() != 'application/json':
                self.close_connection = True
                self.send_json(415, {'error':'json_required'}); return
            raw = self.rfile.read(declared)
            try:
                b=json.loads(raw)
                if not isinstance(b,dict): raise ValueError()
                status=200
                if route == '/api/link':
                    if set(b) != {'url'} or not isinstance(b['url'], str) or len(b['url']) > 4096:
                        raise ValueError()
                    try:
                        r = fetch_link(b['url'])
                    except ValueError as exc:
                        self.send_json(400, {'error': str(exc)}); return
                elif route=='/api/versions':
                    if set(b) - {'version','title','body','source'} or not {'version','title','body'} <= set(b) or not all(isinstance(b[key],str) for key in ('version','title','body')) or ('source' in b and b['source'] != 'wrongbook'):
                        raise ValueError()
                    r=versions.add_version(b['version'],b['title'],b['body'])
                    if b.get('source') == 'wrongbook':
                        r['source'] = 'wrongbook'
                    status=201
                elif route=='/api/version-provenance':
                    allowed = {'version_id','origin_kind','source_version_id','template_id','prompt_id','model','provider','status'}
                    if not {'version_id','origin_kind'} <= set(b) or set(b) - allowed:
                        raise ValueError()
                    r=versions.add_version_provenance(**b); status=201
                elif route=='/api/preview': r=workflow.preview(load_sample(),b.get('instruction'),b.get('provider','synthetic'),b.get('template_version','learning-html-v1'))
                elif route=='/api/cancel': r={'cancelled':workflow.cancel(b['session'],b['approval'])}
                elif route=='/api/confirm': r=workflow.confirm(b['session'],b['approval'])
                elif route=='/api/edit': r=workflow.edit(b['session'],b['candidate'])
                elif route=='/api/review': r=workflow.review(b['session'],b['status'])
                elif route=='/api/rollback': r=workflow.rollback(b['session'],b['target_id'])
                else: r=workflow.history(b['session'])
                self.send_json(status,r)
            except (ValueError,KeyError,TypeError,json.JSONDecodeError): self.send_json(400, {'error':'invalid_request'})
            except ConfigError as exc: self.send_json(503, {'error': exc.code, 'retryable': True})
            except SupabaseConfigError as exc: self.send_json(503, {'error': exc.code})
            except Exception as exc:
                if self.storage_error(exc):
                    self.send_json(502, {'error':'storage_error'})
                else:
                    self.send_json(500, {'error':'internal_error'})
    server=BoundedThreadingHTTPServer((host,port),Handler)
    server.workflow=workflow
    original_shutdown = server.shutdown
    def shutdown_and_close():
        server._closing = True
        original_shutdown()
        workflow.close()
    server.shutdown = shutdown_and_close
    return server

if __name__=='__main__':
    import sys
    create_server(sys.argv[1] if len(sys.argv) > 1 else None,
                  port=int(sys.argv[2]) if len(sys.argv) > 2 else 8765).serve_forever()
