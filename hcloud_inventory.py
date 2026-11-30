#!/usr/bin/env python3
import sys
import time

from hcloud import Client
import os
from configparser import ConfigParser
import json


def read_config() -> ConfigParser:
    inventory_script_dir, _ = os.path.split(__file__)
    config_file = os.path.join(inventory_script_dir, 'hcloud.ini')
    config = ConfigParser()
    config.read(config_file)

    if not config.has_section('hcloud'):
        raise ValueError("Configuration with hcloud section required")

    if 'token' not in config['hcloud']:
        raise ValueError("Configuration with token in hcloud section required")

    return config


def clean_name(name):
    # return name.replace('-', '_')
    return name


def hostvars(server):
    return (clean_name(server['name']), {
        'ansible_host': server['public_net']['ipv4']['ip'],
        'hcloud_server_type': server['server_type']['name'],
        'hcloud_location': server['location']['name']
    })


def get_all_servers(client):
    """Return raw server data so hcloud 2.8 retains the new location field."""
    servers = []
    page = 1

    while page:
        response = client.servers._client.request(
            url='/servers',
            method='GET',
            params={'page': page, 'per_page': client.servers.max_per_page}
        )
        servers.extend(response['servers'])
        page = response.get('meta', {}).get('pagination', {}).get('next_page')

    return servers


def matches(selectors, server):
    """
    :param selectors: section from configuration file, with label-value pairs
    :param server: server dictionary from hcloud API
    :return: if a server satisfies set of criteria as specified in a configuration section
    """
    labels = server['labels'].items()
    # get diff in set of items
    diff = selectors ^ labels
    # any difference must not be in specified criteria, i.e. only additional labels for server are ok
    return not any([key in selectors for key in diff])


def main():
    config = read_config()
    token = config['hcloud']['token']

    client = Client(token)
    all_servers = get_all_servers(client)
    filters = []
    if config.has_section('filters'):
        filters = config.items('filters')

    servers = []
    for server in all_servers:
        if matches(filters, server):
            servers.append(server)

    groups_prefix = 'groups:'
    configured_groups = [section for section in config.sections() if section.startswith(groups_prefix)]
    group_filters = {group_section[len(groups_prefix):]: config.items(group_section)
                     for group_section in configured_groups}

    server_info = dict([hostvars(server) for server in servers])

    ungrouped = set(server_info.keys())

    groups = {}
    for group, selectors in group_filters.items():
        groups[group] = []
        for server in servers:
            if matches(selectors, server):
                name = clean_name(server['name'])
                groups[group].append(name)
                ungrouped.discard(name)

    inventory = {
        '_meta': {
            'hostvars': server_info
        },
        "all": {
            "children": list(groups.keys()) + ["ungrouped"]
        },
        "ungrouped": {
            "hosts": list(server_info.keys())
        }
    }
    for group, hosts in groups.items():
        inventory[group] = {'hosts': hosts}

    json.dump(inventory, sys.stdout)


if __name__ == '__main__':
    main()
