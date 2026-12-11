# -*- coding: utf-8 -*-

#  This file is part of the Calibre-Web (https://github.com/janeczku/calibre-web)
#    Copyright (C) 2018-2020 OzzieIsaacs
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

from flask import g, abort, request, render_template
from flask_themes2 import render_theme_template
from jinja2 import TemplateNotFound
from flask_babel import gettext as _
from werkzeug.local import LocalProxy
from .cw_login import current_user
from sqlalchemy.sql.expression import or_, func

from . import config, constants, logger, ub, themes
from .ub import User


log = logger.create()


def get_active_theme_identifier():
    return themes.get_theme_identifier(config.config_theme, request.blueprint)


def themed_render(template_name, **kwargs):
    active_theme = get_active_theme_identifier()
    try:
        return render_theme_template(active_theme, template_name, _fallback=False, **kwargs)
    except TemplateNotFound:
        default_theme = themes.get_default_theme()["identifier"]
        if active_theme == default_theme:
            raise
        return render_template("_themes/{}/{}".format(default_theme, template_name),
                               _theme=active_theme,
                               **kwargs)

def get_sidebar_config(kwargs=None):
    from . import calibre_db
    kwargs = kwargs or []
    simple = bool([e for e in ['kindle', 'tolino', "kobo", "bookeen"]
                   if (e in request.headers.get('User-Agent', "").lower())])
    if 'content' in kwargs:
        content = kwargs['content']
        content = isinstance(content, (User, LocalProxy)) and not content.role_anonymous()
    else:
        content = 'conf' in kwargs
    sidebar = list()
    sidebar.append({"glyph": "bi-book", "text": _('Books'), "link": 'web.index', "id": "new",
                    "visibility": constants.SIDEBAR_RECENT, 'public': True, "page": "root",
                    "show_text": _('Show recent books'), "config_show":False})
    sidebar.append({"glyph": "bi-fire", "text": _('Hot Books'), "link": 'web.books_list', "id": "hot",
                    "visibility": constants.SIDEBAR_HOT, 'public': True, "page": "hot",
                    "show_text": _('Show Hot Books'), "config_show": True})
    if current_user.role_admin():
        sidebar.append({"glyph": "bi-download", "text": _('Downloaded Books'), "link": 'web.download_list',
                        "id": "download", "visibility": constants.SIDEBAR_DOWNLOAD, 'public': (not current_user.is_anonymous),
                        "page": "download", "show_text": _('Show Downloaded Books'), "no_param":True,
                        "config_show": content})
    else:
        sidebar.append({"glyph": "bi-download", "text": _('Downloaded Books'), "link": 'web.books_list',
                        "id": "download", "visibility": constants.SIDEBAR_DOWNLOAD, 'public': (not current_user.is_anonymous),
                        "page": "download", "show_text": _('Show Downloaded Books'),
                        "config_show": content})
    sidebar.append(
        {"glyph": "bi-star-fill", "text": _('Top Rated Books'), "link": 'web.books_list', "id": "rated",
         "visibility": constants.SIDEBAR_BEST_RATED, 'public': True, "page": "rated",
         "show_text": _('Show Top Rated Books'), "config_show": True})
    sidebar.append({"glyph": "bi-eye", "text": _('Read Books'), "link": 'web.books_list', "id": "read",
                    "visibility": constants.SIDEBAR_READ_AND_UNREAD, 'public': (not current_user.is_anonymous),
                    "page": "read", "show_text": _('Show Read and Unread'), "config_show": content})
    sidebar.append(
        {"glyph": "bi-eye-slash", "text": _('Unread Books'), "link": 'web.books_list', "id": "unread",
         "visibility": constants.SIDEBAR_READ_AND_UNREAD, 'public': (not current_user.is_anonymous), "page": "unread",
         "show_text": _('Show unread'), "config_show": False})
    sidebar.append({"glyph": "bi-shuffle", "text": _('Discover'), "link": 'web.books_list', "id": "rand",
                    "visibility": constants.SIDEBAR_RANDOM, 'public': True, "page": "discover",
                    "show_text": _('Show Random Books'), "config_show": True})
    sidebar.append({"glyph": "bi-tags", "text": _('Categories'), "link": 'web.category_list', "id": "cat",
                    "visibility": constants.SIDEBAR_CATEGORY, 'public': True, "page": "category", "no_param":True,
                    "show_text": _('Show Category Section'), "config_show": True})
    sidebar.append({"glyph": "bi-bookmarks", "text": _('Series'), "link": 'web.series_list', "id": "serie",
                    "visibility": constants.SIDEBAR_SERIES, 'public': True, "page": "series", "no_param":True,
                    "show_text": _('Show Series Section'), "config_show": True})
    sidebar.append({"glyph": "bi-person", "text": _('Authors'), "link": 'web.author_list', "id": "author",
                    "visibility": constants.SIDEBAR_AUTHOR, 'public': True, "page": "author", "no_param":True,
                    "show_text": _('Show Author Section'), "config_show": True})
    sidebar.append(
        {"glyph": "bi-type", "text": _('Publishers'), "link": 'web.publisher_list', "id": "publisher",
         "visibility": constants.SIDEBAR_PUBLISHER, 'public': True, "page": "publisher", "no_param":True,
         "show_text": _('Show Publisher Section'), "config_show":True})
    sidebar.append({"glyph": "bi-flag", "text": _('Languages'), "link": 'web.language_overview', "id": "lang",
                    "visibility": constants.SIDEBAR_LANGUAGE, 'public': (current_user.filter_language() == 'all'),
                    "page": "language", "no_param":True,
                    "show_text": _('Show Language Section'), "config_show": True})
    sidebar.append({"glyph": "bi-star", "text": _('Ratings'), "link": 'web.ratings_list', "id": "rate",
                    "visibility": constants.SIDEBAR_RATING, 'public': True, "no_param":True,
                    "page": "rating", "show_text": _('Show Ratings Section'), "config_show": True})
    sidebar.append({"glyph": "bi-file-earmark", "text": _('File formats'), "link": 'web.formats_list', "id": "format",
                    "visibility": constants.SIDEBAR_FORMAT, 'public': True, "no_param":True,
                    "page": "format", "show_text": _('Show File Formats Section'), "config_show": True})
    if config.db_configured and calibre_db.session:
        for col in calibre_db.get_browseable_cc_columns(config):
            sidebar.append({
                "glyph": "bi-tag",
                "text": col.name,
                "link": 'web.custom_property_list',
                "id": 'custom_column_' + str(col.id),
                "visibility": constants.SIDEBAR_CATEGORY,
                'public': True,
                "page": 'custom_column_' + str(col.id),
                # sidebar visibility for custom properties follows the Categories setting
                "show_text": _('Show Custom Properties Section'),
                "config_show": False,
                "url_kwargs": {'column_id': col.id},
            })
    sidebar.append(
        {"glyph": "bi-folder2-open", "text": _('Archived Books'), "link": 'web.books_list', "id": "archived",
         "visibility": constants.SIDEBAR_ARCHIVED, 'public': (not current_user.is_anonymous), "page": "archived",
         "show_text": _('Show Archived Books'), "config_show": content})
    if not simple:
        sidebar.append(
            {"glyph": "bi-list-ul", "text": _('Books List'), "link": 'web.books_table', "id": "list",
             "visibility": constants.SIDEBAR_LIST, 'public': (not current_user.is_anonymous),
             "show_text": _('Show Books List'), "config_show": content, "no_param":True})
    shelf_sizes_subquery = (ub.session.query(
        ub.BookShelf.shelf.label("shelf_id"),
        func.count(ub.BookShelf.id).label("shelf_size"))
        .group_by(ub.BookShelf.shelf)
        .subquery())
    shelf_rows = (ub.session.query(
        ub.Shelf,
        func.coalesce(shelf_sizes_subquery.c.shelf_size, 0))
        .outerjoin(shelf_sizes_subquery, shelf_sizes_subquery.c.shelf_id == ub.Shelf.id)
        .filter(or_(ub.Shelf.is_public == 1, ub.Shelf.user_id == current_user.id))
        .order_by(ub.Shelf.name)
        .all())
    g.shelves_access = [shelf for shelf, _ in shelf_rows]
    g.shelf_sizes = {shelf.id: shelf_size for shelf, shelf_size in shelf_rows}

    return sidebar, simple


# Returns the template for rendering and includes the instance name
def render_title_template(*args, **kwargs):
    sidebar, simple = get_sidebar_config(kwargs)
    try:
        return themed_render(args[0],
                             instance=config.config_calibre_web_title,
                             sidebar=sidebar,
                             simple=simple,
                             accept=config.config_upload_formats.split(','),
                             **kwargs)
    except PermissionError:
        log.error("No permission to access {} file.".format(args[0]))
        abort(403)
