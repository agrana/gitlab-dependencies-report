import gitlab
import yaml
import re

gl = gitlab.Gitlab('https://oldgitlab.example.com', private_token='TOKEN')
projects = gl.projects.list(all=True)

def parse_ci_file(proj_id, file_path, ref, visited):
    key = f'{proj_id}:{file_path}@{ref}'
    if key in visited:
        return []
    visited.add(key)
    deps = []
    try:
        f = gl.projects.get(proj_id).files.get(file_path=file_path, ref=ref)
        content = f.decode().decode('utf-8')
        data = yaml.safe_load(content)
    except Exception:
        return deps
    if isinstance(data, dict):
        def walk(node):
            if isinstance(node, dict):
                # include dependencies
                if 'include' in node:
                    incs = node['include']
                    if not isinstance(incs, list):
                        incs = [incs]
                    for inc in incs:
                        if isinstance(inc, str):
                            if re.search(r'oldgitlab\.example\.com', inc):
                                deps.append(('include:remote', inc))
                        elif isinstance(inc, dict):
                            if 'project' in inc:
                                deps.append(('include:project', inc['project']))
                                # fetch config from downstream project
                                deps += parse_ci_file(gl.projects.get(inc['project']).id,
                                                      inc['file'], inc.get('ref', 'main'), visited)
                            if 'remote' in inc and re.search(r'oldgitlab\.example\.com', inc['remote']):
                                deps.append(('include:remote', inc['remote']))
                # trigger dependencies
                if 'trigger' in node:
                    trg = node['trigger']
                    if isinstance(trg, str):
                        deps.append(('trigger:project', trg))
                    elif isinstance(trg, dict):
                        if 'project' in trg:
                            deps.append(('trigger:project', trg['project']))
                        if 'include' in trg:
                            deps.append(('trigger:include', trg['include']))
                # needs:project dependencies
                if 'needs' in node and isinstance(node['needs'], list):
                    for need in node['needs']:
                        if isinstance(need, dict) and 'project' in need:
                            deps.append(('needs:project', need['project']))
                # script clone dependencies (basic example)
                if 'script' in node:
                    scripts = node['script']
                    if isinstance(scripts, list):
                        for line in scripts:
                            match = re.search(r'(git clone|terraform).*oldgitlab\.example\.com[/:@]([\w/-]+)', line)
                            if match:
                                deps.append(('script_clone', match.group(2)))
            # traverse children
            if isinstance(node, dict):
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for item in node:
                    walk(item)
        walk(data)
    return deps

for project in projects:
    ci_path = project.attributes.get('ci_config_path', '.gitlab-ci.yml')
    deps = parse_ci_file(project.id, ci_path, project.default_branch, set())
    # write to CSV/report
