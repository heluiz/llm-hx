def verify_mcp(payload):
    import json
    import os
    import pathlib
    import subprocess
    import tempfile
    namespace = {'__name__': 'hx_mcp_test'}
    exec(compile(payload['mcp'], '<hx-mcp>', 'exec'), namespace)
    invoked = []
    page = 'https://playwright.dev/docs/intro'
    relay = namespace['Relay']('http://127.0.0.1:8077/api/agent-tools', 'a' * 64, [page], lambda args: invoked.append(args) or {'text': 'dado externo'})
    def request(identifier, method, params=None):
        return {'jsonrpc': '2.0', 'id': identifier, 'method': method, 'params': params or {}}
    assert 'error' in relay.dispatch(request(0, 'tools/list'))
    init = request(1, 'initialize', {'protocolVersion': '2024-11-05', 'capabilities': {}, 'clientInfo': {'name': 'fixture', 'version': '1'}})
    assert relay.dispatch(init)['result']['protocolVersion'] == '2024-11-05'
    assert relay.dispatch({'jsonrpc': '2.0', 'method': 'notifications/initialized'}) is None
    tools = relay.dispatch(request(2, 'tools/list'))['result']['tools']
    assert len(tools) == 1 and tools[0]['inputSchema']['properties']['url']['enum'] == [page]
    assert 'a' * 64 not in json.dumps(tools)
    bad = request(3, 'tools/call', {'name': 'hx_read_page', 'arguments': {'url': 'http://127.0.0.1:8077/api/session'}})
    assert relay.dispatch(bad)['result']['isError'] and not invoked
    good = request(4, 'tools/call', {'name': 'hx_read_page', 'arguments': {'url': page}})
    assert relay.dispatch(good)['result']['content'][0]['type'] == 'text' and len(invoked) == 1
    assert relay.dispatch(request(5, 'unknown'))['error']['code'] == -32601
    local = namespace['Relay']('http://127.0.0.1:8077/api/agent-tools', 'a' * 64, [], lambda args: {'text': 'local'}, documents=True, audit=True)
    local.dispatch(init)
    names = [tool['name'] for tool in local.dispatch(request(2, 'tools/list'))['result']['tools']]
    assert names == ['hx_read_project_document', 'hx_audit_project']
    assert not local.dispatch(request(3, 'tools/call', {'name': 'hx_read_project_document', 'arguments': {'name': 'PLAN.md'}}))['result'].get('isError')
    assert local.dispatch(request(4, 'tools/call', {'name': 'hx_read_project_document', 'arguments': {'name': '../secret'}}))['result']['isError']
    assert local.dispatch(request(5, 'tools/call', {'name': 'hx_audit_project', 'arguments': {'project': 'other'}}))['result']['isError']
    for endpoint in ['https://outside.example/mcp', 'http://localhost:8077/api/agent-tools']:
        try:
            namespace['Relay'](endpoint, 'a' * 64, [page])
            raise AssertionError('Endpoint externo aceito')
        except ValueError:
            pass
    with tempfile.TemporaryDirectory(prefix='hx-mcp-') as directory:
        helper = pathlib.Path(directory) / 'relay.py'
        helper.write_text(payload['mcp'], encoding='utf-8')
        environment = {**os.environ, 'HX_TOOLS_URL': 'http://127.0.0.1:8077/api/agent-tools', 'HX_TOOLS_TOKEN': 'a' * 64, 'HX_TOOLS_URLS': json.dumps([page]), 'HX_TOOLS_DOCS': '1', 'HX_TOOLS_AUDIT': '1'}
        messages = [init, {'jsonrpc': '2.0', 'method': 'notifications/initialized'}, request(2, 'tools/list'), bad]
        wire = subprocess.run(['python3', '-I', str(helper)], input=''.join(json.dumps(message) + '\n' for message in messages), text=True, capture_output=True, env=environment, timeout=10)
        responses = [json.loads(line) for line in wire.stdout.splitlines()]
        assert wire.returncode == 0 and len(responses) == 3 and not wire.stderr and 'a' * 64 not in wire.stdout
        config = {'$schema': 'https://opencode.ai/config.json', 'autoupdate': False, 'share': 'disabled', 'enabled_providers': ['llamacpp'],
                  'mcp': {'hx_browser': {'type': 'local', 'command': ['python3', '-I', str(helper)], 'enabled': True,
                                         'environment': {key: environment[key] for key in ('HX_TOOLS_URL', 'HX_TOOLS_TOKEN', 'HX_TOOLS_URLS', 'HX_TOOLS_DOCS', 'HX_TOOLS_AUDIT')}}}}
        configuration = pathlib.Path(directory) / 'opencode.json'
        configuration.write_text(json.dumps(config), encoding='utf-8')
        environment.update(OPENCODE_CONFIG=str(configuration), OPENCODE_DISABLE_MODELS_FETCH='1', OPENCODE_DISABLE_LSP_DOWNLOAD='1')
        client = subprocess.run(['/home/agente/.opencode/bin/opencode', 'mcp', 'list'], cwd=directory, env=environment, text=True, capture_output=True, timeout=20)
        assert client.returncode == 0 and 'hx_browser' in client.stdout and 'connected' in client.stdout, client.stdout[:1500] + client.stderr[:500]
    print(json.dumps({'mcpProtocol': 'passed', 'opencodeConnection': 'passed', 'toolsAdvertised': 3}))

verify_mcp(payload)
