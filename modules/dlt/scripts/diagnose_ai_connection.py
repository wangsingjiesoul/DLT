"""只检查已配置端点的DNS/TCP/TLS，不发HTTP、不传密钥、不调用模型。"""
import json
import os
from pathlib import Path
import socket
import ssl
import sys
from urllib.parse import urlsplit
from urllib.request import getproxies

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

if __name__ == '__main__':
    from server.config import load_env_file
    load_env_file()
    endpoint = urlsplit(os.getenv('AI_BASE_URL', ''))
    results = {'model_request_sent': False, 'credentials_transmitted': False,
               'proxy_configured': bool(getproxies()), 'connection_test': 'direct_dns_tcp_tls_only'}
    connection = None
    stage = 'config'
    try:
        if endpoint.scheme != 'https' or not endpoint.hostname:
            raise ValueError('配置缺失')
        stage = 'dns'
        socket.getaddrinfo(endpoint.hostname, endpoint.port or 443)
        results['dns_ok'] = True
        stage = 'tcp'
        connection = socket.create_connection((endpoint.hostname, endpoint.port or 443), timeout=8)
        results['tcp_ok'] = True
        stage = 'tls'
        secure = ssl.create_default_context().wrap_socket(connection, server_hostname=endpoint.hostname)
        results['tls_ok'] = True
        secure.close()
    except Exception as exc:
        results[stage + '_ok'] = False
        results['failure_type'] = type(exc).__name__
    finally:
        if connection:
            connection.close()
    print(json.dumps(results, ensure_ascii=False, indent=2))
