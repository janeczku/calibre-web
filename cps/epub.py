# -*- coding: utf-8 -*-

#  This file is part of the Calibre-Web (https://github.com/janeczku/calibre-web)
#    Copyright (C) 2018 lemmsh, Kennyl, Kyosfonica, matthazinski
#
#  This program is free software: you can redistribute it and/or modify
#  it under the terms of the GNU General Public License as published by
#  the Free Software Foundation, either version 3 of the License, or
#  (at your option) any later version.
#
#  This program is distributed in the hope that it will be useful,
#  but WITHOUT ANY WARRANTY; without even the implied warranty of
#  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#  GNU General Public License for more details.
#
#  You should have received a copy of the GNU General Public License
#  along with this program. If not, see <http://www.gnu.org/licenses/>.

import os
import posixpath
import zipfile
from urllib.parse import unquote, urlsplit
from lxml import etree

from . import isoLanguages, cover
from . import config, logger
from .helper import split_authors
from .epub_helper import get_content_opf, default_ns
from .constants import BookMeta
from .imagemagick import WandException
from .string_helper import strip_whitespaces

log = logger.create()

ONIX_IDENTIFIER_TYPES = {
    '02': 'isbn',
    '03': 'gtin',
    '04': 'upc',
    '05': 'ismn',
    '06': 'doi',
    '13': 'lccn',
    '14': 'gtin',
    '15': 'isbn',
    '23': 'oclc',
    '24': 'isbn',
    '25': 'ismn',
    '26': 'doi',
}


def _resolve_epub_url(base_dir, href):
    """Resolve a local EPUB URL against an archive directory."""
    try:
        url = urlsplit(href)
    except ValueError:
        log.warning('Invalid EPUB cover URL: %s', href)
        return None
    if url.scheme or url.netloc or not url.path:
        log.warning('Unsupported EPUB cover URL: %s', href)
        return None
    if '%2f' in url.path.lower() or '%5c' in url.path.lower():
        log.warning('Invalid encoded separator in EPUB cover URL: %s', href)
        return None
    try:
        path = unquote(url.path, errors='strict')
    except UnicodeDecodeError:
        log.warning('Invalid UTF-8 in EPUB cover URL: %s', href)
        return None
    if '\\' in path or '\x00' in path:
        log.warning('Invalid EPUB cover path: %s', href)
        return None
    path = posixpath.normpath(posixpath.join('/' + base_dir, path)).lstrip('/')
    return path


def _extract_cover(zip_file, cover_file, cover_path, tmp_file_name, media_type=None, visited=None):
    zip_cover_path = _resolve_epub_url(cover_path, cover_file)
    if not zip_cover_path:
        return None
    if visited is None:
        visited = set()
    if zip_cover_path in visited or len(visited) >= 16:
        log.warning('Circular or excessive EPUB cover references: %s', cover_file)
        return None
    visited.add(zip_cover_path)
    extension = posixpath.splitext(zip_cover_path)[1].lower()
    media_extensions = {'image/jpeg': '.jpg', 'image/png': '.png', 'image/webp': '.webp',
                        'image/gif': '.gif', 'image/bmp': '.bmp', 'image/svg+xml': '.svg',
                        'application/xhtml+xml': '.xhtml', 'text/html': '.html'}
    extension = media_extensions.get(media_type, extension)
    if extension not in cover.COVER_EXTENSIONS + ['.gif', '.svg', '.xhtml', '.html']:
        log.warning('Unsupported EPUB cover format: %s', zip_cover_path)
        return None
    try:
        data = zip_file.read(zip_cover_path)
    except KeyError:
        log.warning('EPUB cover resource not found: %s', zip_cover_path)
        return None
    if extension in ('.svg', '.xhtml', '.html'):
        try:
            markup = etree.fromstring(data, parser=etree.XMLParser(resolve_entities=False, no_network=True))
        except etree.XMLSyntaxError as ex:
            log.warning('Cannot parse EPUB cover document %s: %s', zip_cover_path, ex)
            return None
        references = markup.xpath("//*[local-name()='img']/@src | "
                                  "//*[local-name()='image']/@href | "
                                  "//*[local-name()='image']/@*[local-name()='href']")
        if not references and extension != '.svg':
            references = markup.xpath("//@*[contains(local-name(), 'href')]")
        for reference in references:
            result = _extract_cover(zip_file, reference, posixpath.dirname(zip_cover_path),
                                    tmp_file_name, visited=visited)
            if result:
                return result
        log.warning('No usable local image in EPUB cover document: %s', zip_cover_path)
        return None
    if extension in cover.NO_JPEG_EXTENSIONS and not cover.use_IM:
        log.warning('ImageMagick is required for EPUB cover format %s', extension)
        return None
    try:
        return cover.cover_processing(tmp_file_name, data, extension)
    except (WandException, OSError) as ex:
        log.warning('Cannot process EPUB cover %s: %s', zip_cover_path, ex)
        return None


def get_epub_layout(book, book_data):
    file_path = os.path.normpath(os.path.join(config.get_book_path(),
                                              book.path, book_data.name + "." + book_data.format.lower()))

    try:
        tree, __ = get_content_opf(file_path, default_ns)
        p = tree.xpath('/pkg:package/pkg:metadata', namespaces=default_ns)[0]

        layout = p.xpath('pkg:meta[@property="rendition:layout"]/text()', namespaces=default_ns)
    except (etree.XMLSyntaxError, KeyError, IndexError, OSError, UnicodeDecodeError) as e:
        log.error("Could not parse epub metadata of book {} during kobo sync: {}".format(book.id, e))
        layout = []

    if len(layout) == 0:
        return None
    else:
        return layout[0]


def get_epub_info(tmp_file_path, original_file_name, original_file_extension, no_cover_processing):
    """Read an EPUB package and return its import metadata as a BookMeta.

    The package is located via container.xml. Dublin Core metadata, series,
    identifiers and, unless disabled, a cover are extracted. EPUB 2 identifier
    schemes and EPUB 3 identifier-type refinements using supported ONIX codes
    are recognized, as are typed identifier values. UUID and Calibre
    identifiers are excluded from the imported identifier list.

    For EPUB 3 the first title and creator document order take precedence over
    title-type and display-seq refinements. Creator names are imported in their
    display form; EPUB 2 retains the legacy author parsing behavior.

    EPUB 3.3: https://www.w3.org/TR/epub-33/#sec-container-container.xml
              https://www.w3.org/TR/epub-33/#sec-pkg-metadata
              https://www.w3.org/TR/epub-33/#sec-opf-dctitle
              https://www.w3.org/TR/epub-33/#sec-opf-dccreator
              https://www.w3.org/TR/epub-33/#sec-display-seq
              https://www.w3.org/TR/epub-33/#sec-title-type
              https://www.w3.org/TR/epub-33/#sec-opf-dcidentifier
              https://www.w3.org/TR/epub-33/#sec-identifier-type
    """
    ns = {
        'n': 'urn:oasis:names:tc:opendocument:xmlns:container',
        'pkg': 'http://www.idpf.org/2007/opf',
        'dc': 'http://purl.org/dc/elements/1.1/'
    }

    tree, cf_name = get_content_opf(tmp_file_path, ns)

    cover_path = os.path.dirname(cf_name)

    p = tree.xpath('/pkg:package/pkg:metadata', namespaces=ns)[0]

    epub_metadata = {}
    epub3 = tree.get('version', '').split('.')[0] == '3'

    for s in ['title', 'description', 'creator', 'language', 'subject', 'publisher', 'date']:
        if epub3 and s == 'title':
            titles = p.xpath('dc:title', namespaces=ns)
            epub_metadata[s] = strip_whitespaces(titles[0].text or '') if titles else 'Unknown'
            continue
        tmp = p.xpath('dc:%s/text()' % s, namespaces=ns)
        if len(tmp) > 0:
            if s == 'creator':
                authors = [strip_whitespaces(author) for author in tmp] if epub3 else split_authors(tmp)
                epub_metadata[s] = ' & '.join(authors)
            elif s == 'subject':
                epub_metadata[s] = ', '.join(tmp)
            elif s == 'date':
                epub_metadata[s] = tmp[0][:10]
            else:
                epub_metadata[s] = strip_whitespaces(tmp[0])
        else:
            epub_metadata[s] = 'Unknown'

    if epub_metadata['subject'] == 'Unknown':
        epub_metadata['subject'] = ''

    if epub_metadata['publisher'] == 'Unknown':
        epub_metadata['publisher'] = ''

    if epub_metadata['date'] == 'Unknown':
        epub_metadata['date'] = ''

    if epub_metadata['description'] == 'Unknown':
        description = tree.xpath("//*[local-name() = 'description']/text()")
        if len(description) > 0:
            epub_metadata['description'] = description
        else:
            epub_metadata['description'] = ""

    lang = epub_metadata['language'].split('-', 1)[0].lower()
    epub_metadata['language'] = isoLanguages.get_lang3(lang)

    epub_metadata = parse_epub_series(ns, tree, epub_metadata)

    epub_zip = zipfile.ZipFile(tmp_file_path)
    if not no_cover_processing:
        cover_file = parse_epub_cover(ns, tree, epub_zip, cover_path, tmp_file_path)
    else:
        cover_file = None

    onix_vocabulary = 'http://www.editeur.org/ONIX/book/codelists/current.html#'
    prefixes = {'onix': onix_vocabulary}
    declarations = tree.get('prefix', '').split()
    for prefix, vocabulary in zip(declarations[::2], declarations[1::2]):
        if prefix.endswith(':'):
            prefixes[prefix[:-1]] = vocabulary

    identifier_types = {}
    for refinement in p.xpath("pkg:meta[@property='identifier-type']", namespaces=ns):
        prefix, separator, reference = refinement.get('scheme', '').partition(':')
        if not separator or reference != 'codelist5' or prefixes.get(prefix) != onix_vocabulary:
            continue
        refines = refinement.get('refines', '')
        identifier_type = ONIX_IDENTIFIER_TYPES.get(strip_whitespaces(refinement.text or ''))
        if refines.startswith('#') and identifier_type:
            identifier_types[refines[1:]] = identifier_type

    identifiers = []
    for node in p.xpath('dc:identifier', namespaces=ns):
        identifier_value = node.text
        if identifier_value is None:
            continue
        # EPUB 2 uses opf:scheme; EPUB 3 can refine the identifier or use a typed URN.
        identifier_name = node.get('{http://www.idpf.org/2007/opf}scheme')
        if not identifier_name:
            value = strip_whitespaces(identifier_value)
            refined_type = identifier_types.get(node.get('id'))
            is_doi_url = refined_type == 'doi' and value.lower().startswith(
                ('http://doi.org/', 'https://doi.org/', 'http://dx.doi.org/', 'https://dx.doi.org/'))
            doi_path = urlsplit(value).path.lstrip('/') if is_doi_url else ''
            if doi_path:
                identifier_name = refined_type
                identifier_value = unquote(doi_path)
            elif refined_type and (':' not in value or (refined_type == 'doi' and value.startswith('10.'))):
                identifier_name = refined_type
                identifier_value = value
            else:
                if value.lower().startswith('urn:'):
                    value = value[4:]
                identifier_name, __, identifier_value = value.partition(':')
                if not identifier_value or identifier_name.lower() in ('http', 'https'):
                    continue
        if not identifier_value:
            continue
        identifier_name = identifier_name.lower()
        if identifier_name in ('uuid', 'calibre'):
            continue
        identifiers.append([identifier_name, identifier_value])

    if not epub_metadata['title']:
        title = original_file_name
    else:
        title = epub_metadata['title']

    return BookMeta(
        file_path=tmp_file_path,
        extension=original_file_extension,
        title=title.encode('utf-8').decode('utf-8'),
        author=epub_metadata['creator'].encode('utf-8').decode('utf-8'),
        cover=cover_file,
        description=epub_metadata['description'],
        tags=epub_metadata['subject'].encode('utf-8').decode('utf-8'),
        series=epub_metadata['series'].encode('utf-8').decode('utf-8'),
        series_id=epub_metadata['series_id'].encode('utf-8').decode('utf-8'),
        languages=epub_metadata['language'],
        publisher=epub_metadata['publisher'].encode('utf-8').decode('utf-8'),
        pubdate=epub_metadata['date'],
        identifiers=identifiers)


def parse_epub_cover(ns, tree, epub_zip, cover_path, tmp_file_path):
    """Extract and process a cover image from an open EPUB archive.

    Manifest items marked with the EPUB 3 cover-image property or named
    cover-image are tried first. Legacy cover metadata and guide references
    are then used as fallbacks, including images referenced by HTML cover
    documents or SVG covers. URLs are resolved relative to their containing
    document; remote resources are not fetched. JPEG, PNG, WebP, BMP and GIF
    images are supported; non-JPEG conversion requires ImageMagick. SVG is not
    rendered: only locally referenced images are extracted. Return the
    processed cover path, or None if none is found.

    EPUB 3.3: https://www.w3.org/TR/epub-33/#sec-item-resource-properties
              https://www.w3.org/TR/epub-33/#sec-parse-package-urls
              https://www.w3.org/TR/epub-33/#sec-core-media-types
              https://www.w3.org/TR/epub-33/#sec-opf2-meta
              https://www.w3.org/TR/epub-33/#sec-opf2-guide
    """
    cover_section = tree.xpath(
        "/pkg:package/pkg:manifest/pkg:item[@id='cover-image' or "
        "contains(concat(' ', normalize-space(@properties), ' '), ' cover-image ')]",
        namespaces=ns)
    for item in cover_section:
        cover_file = _extract_cover(epub_zip, item.get('href', ''), cover_path, tmp_file_path, item.get('media-type'))
        if cover_file:
            return cover_file

    meta_cover = tree.xpath("/pkg:package/pkg:metadata/pkg:meta[@name='cover']/@content", namespaces=ns)
    if len(meta_cover) > 0:
        cover_section = tree.xpath(
            "/pkg:package/pkg:manifest/pkg:item[@id=$cover]", namespaces=ns, cover=meta_cover[0])
        if not cover_section:
            cover_section = tree.xpath(
                "/pkg:package/pkg:manifest/pkg:item[@properties=$cover]", namespaces=ns, cover=meta_cover[0])
    else:
        cover_section = tree.xpath("/pkg:package/pkg:guide/pkg:reference", namespaces=ns)

    cover_file = None
    for item in cover_section:
        cover_file = _extract_cover(epub_zip, item.get('href', ''), cover_path, tmp_file_path, item.get('media-type'))
        if cover_file:
            break
    return cover_file


def parse_epub_series(ns, tree, epub_metadata):
    """Extract Calibre or EPUB 3 series metadata.

    Calibre's legacy series metadata takes precedence. Otherwise, use the first
    publication-level collection explicitly identified as a series and its
    group position. EPUB 3 also permits other collection types, nested
    collections and hierarchical positions, which cannot all be represented
    by Calibre's single numeric series index.

    EPUB 3.3: https://www.w3.org/TR/epub-33/#sec-belongs-to-collection
              https://www.w3.org/TR/epub-33/#sec-collection-type
              https://www.w3.org/TR/epub-33/#sec-group-position
    """
    series = tree.xpath("/pkg:package/pkg:metadata/pkg:meta[@name='calibre:series']/@content", namespaces=ns)
    if len(series) > 0:
        epub_metadata['series'] = strip_whitespaces(series[0])
    else:
        epub_metadata['series'] = ''

    series_id = tree.xpath("/pkg:package/pkg:metadata/pkg:meta[@name='calibre:series_index']/@content", namespaces=ns)
    if len(series_id) > 0:
        epub_metadata['series_id'] = strip_whitespaces(series_id[0])
    else:
        epub_metadata['series_id'] = '1'

    if not series:
        metadata = tree.xpath('/pkg:package/pkg:metadata', namespaces=ns)[0]
        collections = metadata.xpath("pkg:meta[@property='belongs-to-collection' and not(@refines)]",
                                     namespaces=ns)
        for collection in collections:
            collection_id = collection.get('id')
            name = strip_whitespaces(collection.text or '')
            if not collection_id or not name:
                continue
            refinements = metadata.xpath('pkg:meta[@refines=$ref]', namespaces=ns, ref='#' + collection_id)
            if not any(item.get('property') == 'collection-type' and not item.get('scheme')
                       and (item.text or '').strip() == 'series' for item in refinements):
                continue
            epub_metadata['series'] = name
            positions = [strip_whitespaces(item.text) for item in refinements
                         if item.get('property') == 'group-position' and item.text and item.text.strip()]
            epub_metadata['series_id'] = positions[0] if positions else '1'
            break
    return epub_metadata
