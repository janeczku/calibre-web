# -*- coding: utf-8 -*-

#   This file is part of the Calibre-Web (https://github.com/janeczku/calibre-web)
#     Copyright (C) 2019 pwr
#
#   This program is free software: you can redistribute it and/or modify
#   it under the terms of the GNU General Public License as published by
#   the Free Software Foundation, either version 3 of the License, or
#   (at your option) any later version.
#
#   This program is distributed in the hope that it will be useful,
#   but WITHOUT ANY WARRANTY; without even the implied warranty of
#   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#   GNU General Public License for more details.
#
#   You should have received a copy of the GNU General Public License
#   along with this program. If not, see <http://www.gnu.org/licenses/>.
from functools import cache

from pycountry import languages as pyc_languages

from . import logger
from .iso_language_names import LANGUAGE_NAMES as _LANGUAGE_NAMES
from .string_helper import strip_whitespaces

log = logger.create()


def _copy_fields(l):
    if l is None:
        return None
    l.part1 = getattr(l, 'alpha_2', None)
    l.part3 = getattr(l, 'alpha_3', None)
    return l


def get(name=None, part1=None, part3=None):
    if part3 is not None:
        return _copy_fields(pyc_languages.get(alpha_3=part3))
    if part1 is not None:
        return _copy_fields(pyc_languages.get(alpha_2=part1))
    if name is not None:
        return _copy_fields(pyc_languages.get(name=name))


# English names for valid ISO 639-3 codes missing from the generated translated
# table. The table still takes precedence when a code exists in both.
_FALLBACK_LANGUAGE_NAMES = {
    lang.alpha_3: lang.name
    for lang in pyc_languages
    if getattr(lang, 'alpha_3', None) and getattr(lang, 'name', None)
}


def get_part1_or_part3(code):
    """Return the ISO 639-1 code when one exists, otherwise the ISO 639-3 code."""
    lang = get(part3=code)
    return (lang and lang.part1) or code


_ISO_CODES = frozenset(
    code.lower()
    for lang in pyc_languages
    for code in (getattr(lang, 'alpha_2', None), getattr(lang, 'alpha_3', None))
    if code
)


@cache
def _language_names_for_table(table_key):
    merged = dict(_LANGUAGE_NAMES[table_key])
    taken = {strip_whitespaces(part).lower() for name in merged.values() for part in name.split(",")}
    taken |= {strip_whitespaces(name).lower() for name in merged.values()}
    # Codes are reserved too, so a name like "En" yields "En (enc)" instead of matching the code "en".
    taken |= _ISO_CODES
    for code, name in _FALLBACK_LANGUAGE_NAMES.items():
        if code in merged:
            continue
        if strip_whitespaces(name).lower() in taken:
            name = f"{name} ({code})"
        merged[code] = name
        taken.add(strip_whitespaces(name).lower())
    return merged


def get_language_names(locale):
    """Return localized language names, with ISO 639-3 English names as fallback.

    The generated table only contains the languages Calibre translates. Falling
    back to the ISO 639-3 name keeps every valid code selectable and editable.
    Table entries come first in iteration order so translated names win for
    both display and name-to-code lookups.
    """
    table_key = str(locale) if str(locale) in _LANGUAGE_NAMES else locale.language
    if table_key not in _LANGUAGE_NAMES:
        return None
    return _language_names_for_table(table_key)


def get_language_name(locale, lang_code):
    UNKNOWN_TRANSLATION = "Unknown"
    names = get_language_names(locale)
    if names is None:
        log.error(f"Missing language names for locale: {str(locale)}/{locale.language}")
        return UNKNOWN_TRANSLATION

    name = names.get(lang_code, UNKNOWN_TRANSLATION)
    if name == UNKNOWN_TRANSLATION:
        log.error("Missing translation for language name: {}".format(lang_code))

    return name


def get_language_code_from_name(locale, language_names, remainder=None):
    language_names = set(strip_whitespaces(x).lower() for x in language_names if x)
    lang = list()
    for key, val in get_language_names(locale).items():
        val = strip_whitespaces(val).lower()
        if val in language_names:
            lang.append(key)
            language_names.remove(val)
    if remainder is not None and language_names:
        remainder.extend(language_names)
    return lang


def get_valid_language_codes_from_code(locale, language_names, remainder=None):
    if "" in language_names:
        language_names.remove("")
    wanted = set(language_names)
    lang = [k for k in get_language_names(locale) if k in wanted]
    if remainder is not None:
        found = set(lang)
        remainder.extend(x for x in language_names if x not in found)
    return lang


def _alpha3_from_bibliographic(code):
    bibliographic = pyc_languages.get(bibliographic=code)
    return getattr(bibliographic, 'alpha_3', None) or code


def get_lang3(lang):
    try:
        if len(lang) == 2:
            ret_value = get(part1=lang).part3
        elif len(lang) == 3:
            ret_value = _alpha3_from_bibliographic(lang)
        else:
            ret_value = ""
    except (KeyError, AttributeError):
        ret_value = lang
    return ret_value
