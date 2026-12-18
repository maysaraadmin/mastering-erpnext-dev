"""
Naming examples for Chapter 4.

Each value is something you can put in a DocType's `autoname` property
(or, for the series patterns, in the options of its `naming_series` field).
The comment shows a name it produces.
"""

AUTONAME_EXAMPLES = {
    # Name is the value of a field (the field must be unique)
    "by_field": "field:asset_name",  # "Dell Latitude 7440"
    # Prefix + counter; the dots separate the parts and are not part of the name
    "series": "AST-.#####",  # AST-00001
    "series_with_year": "AST-.YYYY.-.#####",  # AST-2024-00001
    # The user picks one of the options of the naming_series Select field
    "naming_series_field": "naming_series:",
    # Expression with field values and a counter
    "expression": "format:AST-{asset_category}-{####}",  # AST-Laptops-0001
    # Random 10-character hash
    "random": "hash",
    # The user types the name
    "prompt": "prompt",
}

# Options of a naming_series Select field: one pattern per line
NAMING_SERIES_OPTIONS = "AST-.YYYY.-.#####\nAST-IT-.#####"
