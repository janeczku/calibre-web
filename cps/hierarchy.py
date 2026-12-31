# -*- coding: utf-8 -*-
# This file is part of Calibre-Web, licensed under GPL-3.0-or-later.

"""Calibre category paths, independent of Flask and SQLAlchemy."""

from itertools import groupby
from operator import itemgetter


# Calibre's supported hierarchy separators, including their spaced variants.
SEPARATORS = ('.', '/', ' / ', '>', ' > ', '|', ' | ')


def configured_separator(value='.'):
    """Unknown declarations stay flat; missing declarations use Calibre's dot."""
    return value if isinstance(value, str) and value in SEPARATORS else None


def components(value, separator='.'):
    """Keep non-canonical paths literal, as Calibre's tag browser does.

    A missing separator denotes a flat field. Do not repair empty levels or
    whitespace: doing so would change the identity of the stored value.
    """
    if not separator:
        return (value,)
    parts = tuple(part.strip() for part in value.split(separator))
    if not all(parts) or separator.join(parts) != value:
        return (value,)
    return parts


def contains(value, path, separator='.'):
    """Whether a stored value belongs to a node, including its descendants."""
    if not isinstance(value, str) or not isinstance(path, str):
        return False
    parent = components(path, separator)
    child = components(value, separator)
    return child[:len(parent)] == parent


def build_tree(rows, separator='.', reverse=False):
    """Build nodes from (book_id, value) rows ordered by book_id.

    Only the current book's ancestors are held in a set. A book assigned to a
    parent and child, or several siblings, contributes once to each ancestor.
    The caller must filter visibility before supplying rows.
    """
    roots = {}
    nodes = {}
    for _, values in groupby(rows, key=itemgetter(0)):
        seen = set()
        for _, value in values:
            if not isinstance(value, str) or not value:
                continue
            parts = components(value, separator)
            children = roots
            for depth, name in enumerate(parts, 1):
                key = parts[:depth]
                if key not in nodes:
                    node = {'name': name, 'path': (separator or '').join(key),
                            'count': 0, 'children': {}}
                    nodes[key] = node
                    children[name] = node
                node = nodes[key]
                if key not in seen:
                    node['count'] += 1
                    seen.add(key)
                children = node['children']

    def ordered(values):
        return sorted(values, key=lambda node: (node['name'].lower(), node['name']), reverse=reverse)

    # Iterative finalization also handles deep metadata without Python recursion.
    for node in nodes.values():
        node['children'] = ordered(node['children'].values())
    return ordered(roots.values())


def find_node(tree, path, separator='.'):
    children = tree
    node = None
    for name in components(path, separator):
        node = next((child for child in children if child['name'] == name), None)
        if node is None:
            return None
        children = node['children']
    return node


def breadcrumbs(path, separator='.'):
    parts = components(path, separator)
    return [(name, (separator or '').join(parts[:index]))
            for index, name in enumerate(parts, 1)]
