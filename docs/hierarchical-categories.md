# Hierarchical categories

The Categories page retains its existing flat list by default. Choose **Tree
view** to browse Calibre tags as expandable branches using the separator
configured for that field. The default is the period. The browser
creates virtual parents, so `Science.Physics.Optics` can be navigated even when
neither `Science` nor `Science.Physics` is stored as a separate tag.

Expand a branch using its disclosure triangle or the keyboard. Follow the name
to list books in that category and all of its descendants. A book in several
children, or both the parent and a child, is counted once in each ancestor.
Existing tag links continue to select the exact tag. **List view** restores the
traditional category index. The view preference uses the existing user settings
(or the session for anonymous browsing).

## Custom columns

In Calibre Desktop, declare the desired column hierarchical in Preferences →
Look & feel → Tag browser → Hierarchy and searching. Calibre-Web reads the
library's `categories_using_hierarchy` preference, using lookup keys such as
`#genre`. Declared text columns (single or multiple) and enumerations appear in
the tree's **Browse** selector. Ignored columns and the configured read-status
column are excluded. Numeric, rating, boolean, series and composite fields are
not added as hierarchical text categories.

There is no Dewey-specific interpretation: the hierarchy follows the stored
paths. Merely storing `500`, `510` and `510.3` does not declare `510` a child of
`500`. No metadata or library preference is rewritten, and no schema migration
or additional dependency is required.

## Path rules and visibility

The separator is read per field from Calibre's
`categories_hierarchy_separators` preference. Supported separators match Calibre:
`.`, `/`, ` / `, `>`, ` > `, `|` and ` | `. A missing separator preference uses
the traditional period; an explicitly unsupported separator leaves values flat.
The active separator is shown above the tree. Missing or invalid hierarchy
preferences do not enable custom columns automatically; the explicit tag tree
remains available. Empty levels, leading/trailing separators and extra whitespace
that does not match the selected separator remain literal flat values, consistent with Calibre's
canonical path parsing. For example, `A..B` is not silently changed to `A.B`.

A separator is a literal string, including any surrounding spaces. Select
` > ` for values such as `Domain > 220.6 > Subcategory`, or ` | ` for
`Domain | 220.6 | Subcategory`. The `220.6` component stays intact with either
separator. A path can have three, four or more levels. Use `>` without spaces
only for values stored without spaces around the separator.

Changing a separator does not convert stored values. An existing dot-separated
Genre path remains untouched and is displayed as a single value when ` > ` is
selected. To adopt a different separator, update the path values explicitly in
Calibre as a separate metadata operation. Do not blindly replace dots in other
fields: a non-hierarchical Dewey column containing `220.6` or `322.23` stays an
ordinary metadata field and is never inferred to be hierarchical.

Paths retain their case: virtual branches `A` and `a` remain distinct. The same
rule is used by the tree and SQL selection; existing exact tag links and access
restrictions keep their current behavior. No Unicode or numeric normalization
is applied.

The tree, counts and book results use the existing content restrictions,
language filter and archive policy. A branch without visible books is not
exposed through the new navigation. The special untagged category remains
available for tags. Search syntax, metadata editing, shelves and Kobo syncing
are unchanged.

## OPDS

The OPDS root adds a **Tree view** entry alongside the existing category index.
The new navigation endpoint is `/opds/category/tree`; it lists tags and declared
custom columns. Field and node are encoded as query parameters, including `#`
in a custom lookup name. Each node offers **All books** for its complete subtree
and links to its children. Acquisition and navigation pagination retain the
selected field and node. Legacy `/opds/category/<id>` feeds remain exact.

## Implementation and tests

`cps/hierarchy.py` is independent of Flask and SQLAlchemy. It consumes visible
book/value rows ordered by book ID, accumulating each book's ancestors once.
`CalibreDB` adapts tags and custom-column relationships. Selection uses an
SQLite function registered through the existing `create_functions()` mechanism,
with the same canonical-path predicate as the tree. This avoids wildcard/case
mismatches and variable-sized SQL parameter lists. No process-wide hierarchy
cache or query-per-node loop is introduced.

See `test/hierarchy/README.md` for the isolated synthetic library, regression
suite and browser preview. The tests require the application's existing runtime
dependencies and the standard-library `unittest` runner.
