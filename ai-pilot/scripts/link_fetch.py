import html
import http.client
import ipaddress
import re
import socket
import ssl
import urllib.parse

MAX_BYTES = 512 * 1024


def _assert_public(address):
    mapped = getattr(address, 'ipv4_mapped', None)
    if mapped is not None:
        _assert_public(mapped)
        return
    if (not address.is_global or address.is_multicast or address.is_unspecified
            or address.is_reserved or address.is_loopback or address.is_link_local):
        raise ValueError('private_address_blocked')


def _connect(address, port, timeout=5):
    sock = socket.create_connection((str(address), port), timeout=timeout)
    try:
        peer = sock.getpeername()[0]
        _assert_public(ipaddress.ip_address(peer))
        return sock
    except Exception:
        sock.close()
        raise


def _resolve_public(host, port):
    try:
        address = ipaddress.ip_address(host)
        rows = [(address, port)]
    except ValueError:
        try:
            rows = [(ipaddress.ip_address(row[4][0]), row[4][1])
                    for row in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
        except OSError as exc:
            raise ValueError('host_unavailable') from exc
    addresses = list(dict.fromkeys(address for address, _ in rows))
    if not addresses:
        raise ValueError('private_address_blocked')
    for address in addresses:
        _assert_public(address)
    return addresses


def _validate(url):
    parsed = urllib.parse.urlsplit(url)
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('invalid_url')
    try:
        port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    except ValueError as exc:
        raise ValueError('invalid_url') from exc
    return parsed, port


def extract_html(source):
    title = re.search(r'<title[^>]*>(.*?)</title\s*>', source, re.I | re.S)
    source = re.sub(r'<(script|style|noscript|svg|title)[^>]*>.*?</\1\s*>', ' ', source, flags=re.I | re.S)
    text = re.sub(r'<[^>]+>', ' ', source)
    return {'title': html.unescape(re.sub(r'\s+', ' ', title.group(1)).strip()) if title else '',
            'text': html.unescape(re.sub(r'\s+', ' ', text)).strip()[:100000]}


def _request(parsed, port, address):
    target = urllib.parse.urlunsplit(('', '', parsed.path or '/', parsed.query, ''))
    if parsed.scheme == 'https':
        conn = http.client.HTTPSConnection(parsed.hostname, port, timeout=5, context=ssl.create_default_context())
        raw_socket = _connect(address, port)
        conn.sock = conn._context.wrap_socket(raw_socket, server_hostname=parsed.hostname)
    else:
        conn = http.client.HTTPConnection(parsed.hostname, port, timeout=5)
        conn.sock = _connect(address, port)
    try:
        conn.request('GET', target, headers={'Host': parsed.netloc, 'User-Agent': 'LearningAssistant/1.0', 'Accept': 'text/html,text/plain,application/pdf', 'Connection': 'close'})
        response = conn.getresponse()
        if response.status in (301, 302, 303, 307, 308):
            raise ValueError('redirect_not_allowed')
        body = response.read(MAX_BYTES)
        content_type = response.headers.get_content_type()
        charset = response.headers.get_content_charset() or 'utf-8'
        decoded = body.decode(charset, errors='replace')
        if content_type == 'application/pdf':
            return {'title': parsed.path.rsplit('/', 1)[-1] or 'PDF', 'text': '此链接为 PDF，请下载后上传文件读取。'}
        return extract_html(decoded)
    finally:
        conn.close()


def fetch_link(url):
    parsed, port = _validate(url)
    addresses = _resolve_public(parsed.hostname, port)
    last_error = None
    for address in addresses:
        try:
            return _request(parsed, port, address)
        except ValueError:
            raise
        except (OSError, http.client.HTTPException, ssl.SSLError) as exc:
            last_error = exc
    raise ValueError('fetch_failed') from last_error
